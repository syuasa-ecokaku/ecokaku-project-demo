"""Chromium checks for shared battery and solar power application stages."""
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from department_notices_smoke import fixture
from power_mock_smoke import server
from verified_cdn import verified_cdn


STAGES = [
    ('consultation', '事前相談'), ('connection', '接続検討申込'), ('main', '本申込・工事費'),
    ('aggregator', '名義・設備変更'), ('grid', '連系準備・受電'), ('operation', '商用運転・市場参入'),
    ('withdrawal', '取下'),
]


def run():
    raw = (Path(__file__).resolve().parents[1] / 'index.html').read_text()
    body = fixture(raw, 'window.solarTestCases=lifecycleSources;')
    with server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 1440, 'height': 1050})
        page.set_default_timeout(8000)
        verified_cdn(page)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route(url, lambda route: route.fulfill(body=body, content_type='text/html'))
        page.goto(url, wait_until='networkidle')
        frame = page.frame_locator('#codex-visualization')
        workspace = frame.locator('#power-workspace')
        groups = workspace.locator('#pin-nonbattery-group')
        dialog = frame.locator('#case-lifecycle-dialog')
        table = workspace.locator('#power-bulk-scroll table')

        def bulk(business):
            frame.locator('[data-page=power]').click()
            workspace.locator('[data-power-business=' + business + ']').click()
            workspace.locator('[data-power-tab=bulk]').click()

        def cases():
            return page.frames[1].evaluate('() => solarTestCases()')

        def get_case(case_id, business):
            return next(c for c in cases() if c['id'] == case_id and c.get('businessId', 'solar') == business)

        def cell(case_id, key):
            return table.locator(f'[data-power-field="{key}"][data-project="{case_id}"]')

        def save():
            workspace.locator('[data-power-action=saveAll]').click()
            expect(workspace.locator('#power-message')).to_contain_text('ブラウザー内に保存しました')

        def fields():
            # Compare the same column on an editable row when a battery demo row marks it inapplicable.
            return table.evaluate('''table => [...table.tBodies[0].rows[0].cells].map((_, index) => {
                const controls = [...table.tBodies[0].rows].map(row =>
                    [...row.cells[index].querySelectorAll('[data-power-field], [data-power-na]')]);
                return controls[0].map((_, i) => {
                    const el = controls.find(row => row[i] && !row[i].disabled)?.[i] || controls[0][i];
                    return [el.tagName, el.getAttribute('type'), el.getAttribute('min'),
                        el.getAttribute('step'), el.getAttribute('list'), el.required,
                        [...(el.options || [])].map(o => [o.value, o.text])];
                });
            })''')

        def numbers(catalog):
            return {c['internalId']: (c.get('baseNumber', c['id']), c.get('formalNumber'), c.get('revision', 0))
                    for c in catalog}

        bulk('solar')
        assert groups.locator('option').all_text_contents() == [
            '基本情報・設備（新設）', '基本情報・設備（既設）', *[label for _, label in STAGES]
        ]
        print('PASS ① nine solar input sections in requested order')
        frame.locator('#power-demo-main .s-title [data-lc-new=power]').click()
        dialog.locator('#lc-solar-name').fill('八ヶ岳東試験設備')
        dialog.locator('#lc-solar-address').fill('架空県八ヶ岳市東1番')
        dialog.locator('#lc-solar-caseType').select_option('new')
        dialog.locator('#lc-submit').click()
        expect(dialog).to_be_hidden()
        new_case = next(c for c in cases() if c['name'] == '八ヶ岳東試験設備')
        new_id = new_case['id']
        assert new_case['baseNumber'].startswith('G-')

        existing_id = 'P-00001'  # Intentionally the same ID as a battery case.
        groups.select_option('existing')
        frame.locator('#power-demo-main').get_by_role('button', name='既設情報を登録', exact=True).click()
        dialog.locator('#lc-solar-query').fill(existing_id)
        dialog.locator('[data-solar-search]').click()
        dialog.locator('#solar-search-results [data-solar-open]').click()
        dialog.locator('#lc-submit').click()
        expect(dialog).to_be_hidden()
        initial_cases = cases()
        battery_before = [c for c in initial_cases if c.get('businessId') == 'battery']
        solar_existing_before = get_case(existing_id, 'solar')

        for stage, label in STAGES:
            bulk('battery')
            workspace.locator('#power-bulk-stage').select_option(stage)
            battery_headers = table.locator('th').all_text_contents()
            battery_fields = fields()
            bulk('solar')
            groups.select_option(stage)
            expect(workspace.locator('#power-bulk-heading')).to_have_text(label)
            assert table.locator('th').all_text_contents() == battery_headers, stage
            solar_fields = fields()
            assert solar_fields == battery_fields, (stage, solar_fields, battery_fields)
            rows = table.locator('tbody tr')
            assert set(rows.evaluate_all('(rows) => rows.map(row => row.dataset.powerBulkRow)')) == {new_id, existing_id}
            expect(table.locator('tbody tr[data-business=solar]')).to_have_count(2)
        print('PASS ② all seven stages match battery columns, control types, options and validation attributes')

        groups.select_option('consultation')
        cell(new_id, 'preconsultationAppliedAt').fill('2026-05-11')
        cell(new_id, 'preconsultationAnsweredAt').fill('2026-05-15')
        save()
        page.reload(wait_until='networkidle')
        bulk('solar')
        groups.select_option('consultation')
        expect(cell(new_id, 'preconsultationAppliedAt')).to_have_value('2026-05-11')
        expect(cell(new_id, 'preconsultationAnsweredAt')).to_have_value('2026-05-15')
        expect(cell(existing_id, 'preconsultationAppliedAt')).to_have_value('')
        expect(cell(existing_id, 'preconsultationAnsweredAt')).to_have_value('')
        groups.select_option('connection')
        expect(cell(existing_id, '24')).to_have_value('')
        expect(cell(existing_id, 'connectionAnsweredAt')).to_have_value('')
        print('PASS ③ consultation dates persisted after reload on the same solar case only')

        groups.select_option('aggregator')
        cell(existing_id, 'equipmentChangeRequest').fill('PCS型式の切り替え')
        cell(existing_id, '66').fill('2026-06-09')
        save()
        assert get_case(existing_id, 'solar')['power']['solarStages']['values']['66'] == '2026-06-09'
        assert get_case(existing_id, 'solar')['power']['solarStages']['values']['equipmentChangeRequest'] == 'PCS型式の切り替え'
        assert numbers(cases()) == numbers(initial_cases)
        print('PASS ④ existing P saved an equipment change with earlier stages empty and numbering and case count unchanged')

        cell(existing_id, '66').fill('2026-06-13')
        groups.select_option('main')
        cell(existing_id, '44').fill('-1')
        workspace.locator('[data-power-action=saveAll]').click()
        expect(workspace.locator('.pw-errors')).to_contain_text('0以上の数値')
        assert get_case(existing_id, 'solar')['power']['solarStages']['values']['66'] == '2026-06-09'
        workspace.locator('[data-power-action=cancelAll]').click()
        expect(cell(existing_id, '44')).to_have_value('')
        groups.select_option('aggregator')
        expect(cell(existing_id, '66')).to_have_value('2026-06-09')
        expect(cell(new_id, '66')).to_have_value('')
        assert [c for c in cases() if c.get('businessId') == 'battery'] == battery_before
        print('PASS ⑤ cancel restored saved values across stages and edits did not reach other solar or battery cases')

        for stage, key, value in [
            ('connection', '31', '000042'), ('main', '44', '1234'),
            ('grid', 'utility', '東京電力'), ('operation', '100', '2026-08-01'),
        ]:
            groups.select_option(stage)
            control = cell(new_id, key)
            if stage == 'grid':
                control.select_option(value)
            else:
                control.fill(value)
            save()
            expect(cell(new_id, key)).to_have_value(value)
        groups.select_option('connection')
        cell(new_id, '7').fill('電力申請時の名称')
        save()
        groups.select_option('new')
        workspace.locator(f'[data-solar-row="{new_case["internalId"]}"] [data-solar-mode=new]').click()
        dialog.locator('#lc-solar-name').fill('八ヶ岳東試験設備 改名')
        dialog.locator('#lc-submit').click()
        expect(dialog).to_be_hidden()
        groups.select_option('connection')
        expect(cell(new_id, '7')).to_have_value('電力申請時の名称')
        expect(cell(new_id, '31')).to_have_value('000042')
        print('PASS all remaining stages save real inputs and basic edits retain independent application fields')

        table.locator(f'[data-power-bulk-row="{existing_id}"]').get_by_role('button', name=f'{existing_id}の案件詳細').click()
        expect(dialog.locator('#lc-solar-name')).to_have_value(solar_existing_before['name'])
        dialog.locator('[data-lc-close]').first.click()

        before_failure = cases()
        page.evaluate('''() => {
            window.originalSetItem = Storage.prototype.setItem;
            Storage.prototype.setItem = function(key, value) {
                if (key.includes('case-lifecycle')) throw new DOMException('quota', 'QuotaExceededError');
                return window.originalSetItem.call(this, key, value);
            };
        }''')
        cell(new_id, '31').fill('000043')
        workspace.locator('[data-power-action=saveAll]').click()
        expect(workspace.locator('#power-message')).to_contain_text('下書きは保持')
        assert cases() == before_failure
        expect(cell(new_id, '31')).to_have_value('000043')
        page.evaluate('() => Storage.prototype.setItem = window.originalSetItem')
        save()
        assert get_case(new_id, 'solar')['power']['solarStages']['values']['31'] == '000043'
        print('PASS storage failure restored committed state, retained the draft, and allowed retry')

        groups.select_option('withdrawal')
        cell(existing_id, 'withdrawalOwner').select_option(label='申請担当A')
        cell(existing_id, 'withdrawalDate').fill('2026-07-20')
        cell(existing_id, 'withdrawalReason').fill('書類を差し替え')
        save()
        withdrawn = get_case(existing_id, 'solar')
        assert withdrawn['power']['solarStages']['values']['withdrawalReason'] == '書類を差し替え'
        assert withdrawn.get('phase') == solar_existing_before.get('phase')
        assert withdrawn.get('stage') == solar_existing_before.get('stage')
        assert numbers(cases()) == numbers(initial_cases)
        assert not errors, errors
        print('PASS withdrawal records the three fields without closing the case')
        browser.close()


if __name__ == '__main__':
    run()
