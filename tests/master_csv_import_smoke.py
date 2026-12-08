"""Exercise CSV imports through master management, with a 900-facility portfolio."""
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from department_notices_smoke import fixture
from power_mock_smoke import server
from verified_cdn import verified_cdn


def run():
    raw = (Path(__file__).resolve().parents[1] / 'index.html').read_text()
    body = fixture(raw, "window.csvTest = {cases: solarSources, masters: () => pcmData};")
    with server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        page.set_default_timeout(30000)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        verified_cdn(page)
        page.route(url, lambda route: route.fulfill(body=body, content_type='text/html'))
        page.goto(url, wait_until='networkidle')
        frame = page.frame_locator('#codex-visualization')
        panel = frame.locator('#settings-demo-detail')
        dialog = frame.locator('#case-lifecycle-dialog')

        def settings():
            frame.locator('[data-page=settings]').click()
            frame.get_by_role('tab', name='マスター管理').click()

        def open_csv(kind):
            panel.locator('[data-pcm-screen='+kind+']').click()
            panel.locator('#master-csv-open').click()

        def load(text, codec='utf-8-sig'):
            dialog.locator('#master-csv-file').set_input_files(
                {'name': '台帳.csv', 'mimeType': 'text/csv', 'buffer': text.encode(codec)})

        def summary(new, dup=0, err=0):
            expect(dialog.locator('#master-csv-preview [role=status]')).to_have_text(
                f'新規 {new} 件 ／ 重複候補 {dup} 件 ／ 入力エラー {err} 件')

        def commit():
            dialog.locator('#master-csv-save').click()
            expect(dialog).to_be_hidden(timeout=120000)

        def close():
            dialog.locator('[data-lc-close]').first.click()

        settings()
        open_csv('employees')
        with page.expect_download() as download:
            dialog.locator('#master-csv-template').click()
        path = Path(download.value.path())
        assert path.read_text('utf-8-sig').startswith('社員コード,氏名,')
        load('社員コード,氏名,備考\n00012,取込社員,"引用""符,改行\nあり"\n00013,二重A,\n00013,二重B,\n00014,,')
        summary(1, 2, 1)
        dialog.locator('[data-csv-filter="重複候補"]').click()
        expect(dialog.locator('#master-csv-table tbody tr')).to_have_count(2)
        dialog.locator('[data-csv-filter="入力エラー"]').click()
        expect(dialog.locator('#master-csv-table tbody tr')).to_have_count(1)
        expect(dialog.locator('#master-csv-table')).to_contain_text('氏名は必須')
        commit()
        expect(panel.get_by_text('取込社員', exact=True)).to_be_visible()
        for kind, text in [
            ('assignees', '社員コード,表示順\n00012,11'),
            ('customers', '顧客名,営業担当者の社員コード\n架空取込法人,00012'),
            ('suppliers', '仕入先コード,会社名,電話番号\nCSV-S1,取込用卸,0123456789')
        ]:
            open_csv(kind)
            load(text, 'cp932')
            summary(1)
            commit()
            open_csv(kind)
            load(text)
            summary(0, 1)
            close()
        panel.locator('[data-pcm-screen=legacy]').click()
        kinds = panel.locator('#settings-master-kind option').all_text_contents()
        assert len(kinds) == 6
        for kind in kinds:
            panel.locator('#settings-master-kind').select_option(kind)
            panel.locator('#master-csv-open').click()
            load('名称,有効状態\n検証用'+kind+',有効')
            summary(1)
            commit()
        # A quota failure must leave both the screen and stored master unchanged. The same file can retry.
        open_csv('employees')
        load('社員コード,氏名\nCSV-RETRY,再試行対象')
        summary(1)
        page.evaluate("""() => {
            const original=Storage.prototype.setItem;
            Storage.prototype.setItem=function(k,v){
                if(k.includes('case-lifecycle'))throw new DOMException('quota','QuotaExceededError');
                return original.call(this,k,v);
            };
            window.restoreCsvStorage=()=>{Storage.prototype.setItem=original;};
        }""")
        dialog.locator('#master-csv-save').click()
        expect(dialog.locator('#lc-error')).to_contain_text('保存容量')
        assert not page.frames[1].evaluate("csvTest.masters().employees.some(e=>e.code==='CSV-RETRY')")
        page.evaluate('restoreCsvStorage()')
        commit()
        print('PASS quota failure rolls back and retry inserts once', flush=True)
        print('PASS all purchasing, customer, employee, and six shared masters', flush=True)
        open_csv('solar-existing')
        load('所在地\n架空県')
        expect(dialog.locator('#lc-error')).to_contain_text('テンプレートにない列')
        load('案件名称,設備認定日\n架空設備,2026/2/30')
        summary(0, 0, 1)
        load('案件名称,案件番号\n登録済み番号,P-00005')
        summary(0, 1)
        data = '案件番号,案件名称,案件住所,設備認定ID,申請区分,連系日,発電出力\r\n' + '\r\n'.join(
            f'{"P-08123" if i == 0 else ""},CSV発電所{i:04d},架空町{i:04d}番,CSV-{i:04d},FIT,2025/1/9,49.5'
            for i in range(900))
        load(data)
        summary(900)
        expect(dialog.locator('#master-csv-save')).to_be_disabled()
        close()
        expect(panel.locator('#solar-master-rows')).not_to_contain_text('CSV発電所0000')
        open_csv('solar-existing')
        load(data)
        summary(900)
        dialog.locator('#master-csv-formal').check()
        commit()
        print('PASS 900 solar facilities committed', flush=True)
        page.reload(wait_until='networkidle', timeout=120000)
        settings()
        open_csv('solar-existing')
        load(data)
        summary(0, 900)
        close()
        source = page.frames[1].evaluate("""() => {
            const cases=csvTest.cases().filter(s=>s.name.startsWith('CSV発電所'));
            const s=cases.find(s=>s.formalNumber==='P-08123');
            return [cases.length,new Set(cases.map(s=>s.formalNumber)).size,s.power.solarExisting.gridDate,
                    s.power.solarExisting.generationOutput,csvTest.masters().employees.find(e=>e.code==='00012').memo,
                    Object.values(csvTest.masters().commonMasters).every(a=>a.some(r=>r.name?.startsWith('検証用')))];
        }""")
        assert source == [900, 900, '2025-01-09', 49.5, '引用"符,改行\nあり', True], source
        frame.locator('[data-page=power]').click()
        power = frame.locator('#power-workspace')
        power.locator('[data-power-business=solar]').click()
        power.locator('[data-power-tab=bulk]').click()
        power.locator('#pin-nonbattery-group').select_option('existing')
        frame.locator('#power-demo-main .s-title [data-lc-new=power]').click()
        dialog.locator('#lc-solar-query').fill('P-08123')
        dialog.locator('[data-solar-search]').click()
        expect(dialog.locator('#solar-search-results')).to_contain_text('CSV発電所0000')
        print('PASS reload, re-import, original P number and power department search', flush=True)
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    run()
