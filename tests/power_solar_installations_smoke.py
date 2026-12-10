"""Solar workbook registration and duplicate checks in Chromium."""
from pathlib import Path
import subprocess

from playwright.sync_api import expect, sync_playwright

from department_notices_smoke import fixture
from power_mock_smoke import server
from verified_cdn import verified_cdn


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
        dialog = frame.locator('#case-lifecycle-dialog')
        groups = workspace.locator('#pin-nonbattery-group')
        header = frame.locator('#power-demo-main .s-title [data-lc-new=power]')

        def cases():
            return page.frames[1].evaluate('() => solarTestCases()')

        def case(number):
            return next(s for s in cases() if (s.get('formalNumber') or s.get('baseNumber') or s['id']) == number
                        and s.get('businessId') != 'battery')

        def field(key):
            return dialog.locator('#lc-solar-' + key)

        def fill(**values):
            for key, value in values.items():
                field(key).fill(value)

        def options(key):
            return field(key).locator('option').all_text_contents()

        def submit(success=True):
            dialog.locator('#lc-submit').click()
            if success:
                expect(dialog).to_be_hidden()

        def close():
            dialog.locator('[data-lc-close]').first.click()

        def bulk(group='new'):
            frame.locator('[data-page=power]').click()
            workspace.locator('[data-power-business=solar]').click()
            workspace.locator('[data-power-tab=bulk]').click()
            groups.select_option(group)

        def search(query):
            expect(header).to_have_text('既設案件を検索・編集')
            header.click()
            expect(dialog.get_by_role('heading', name='既設案件の検索')).to_be_visible()
            expect(dialog.locator('[data-solar-direct]')).to_have_count(0)
            field('query').fill(query)
            dialog.locator('[data-solar-search]').click()

        def open_result(source):
            dialog.locator('[data-solar-open="' + source['internalId'] + '"]').click()

        def row(source):
            return workspace.locator('[data-solar-row="' + source['internalId'] + '"]')

        def edit(source, mode):
            row(source).locator('[data-solar-mode=' + mode + ']').click()

        master = frame.locator('#settings-demo-detail')

        def open_master():
            frame.locator('[data-page=settings]').click()
            frame.get_by_role('tab', name='マスター管理').click()
            master.locator('[data-pcm-screen=solar-existing]').click()

        def start_direct():
            open_master()
            master.get_by_role('button', name='既設案件を登録', exact=True).click()
            expect(dialog.get_by_role('heading', name='基本情報・設備（既設）')).to_be_visible()

        initial_count = len(cases())
        bulk()
        assert groups.locator('option').all_text_contents()[:2] == ['基本情報・設備（新設）', '基本情報・設備（既設）']
        assert workspace.locator('thead tr').last.locator('th').all_text_contents() == [
            '起案区分', '申請区分', '事業種別', '案件名称', '担当者', '案件住所', '地目', '地積', '申請名義',
            'AC発電出力', '設備区分', 'DC出力・容量', '型式', '数量', 'PCS型式', 'PCS台数', '仲介・紹介者']
        samples = workspace.locator('.solar-new-list tbody[data-solar-row]')
        expect(samples).to_have_count(4)
        for i, (name, dc, qty) in enumerate([
            ('須賀川', '25,200 kW', '43,449 枚'), ('旭市', '1,762.62 kW', '3,039 枚'),
            ('坂東市', '110.2 kW', '190 枚'), ('鹿沼市', '385.92 kW', '640 枚')
        ]):
            sample = samples.nth(i)
            expect(sample).to_contain_text(name)
            expect(sample).to_contain_text(dc)
            expect(sample).to_contain_text(qty)
            expect(sample.locator('tr')).to_have_count(2 if i == 3 else 1)
        hybrid = samples.nth(3)
        expect(hybrid.locator('.solar-battery-line')).to_contain_text('396.80 kWh')
        expect(hybrid.locator('.solar-battery-line')).to_contain_text('SigenStack BAT12.0')
        expect(hybrid.locator('.solar-battery-line')).to_contain_text('32 台')
        expect(hybrid.locator('.pw-pin-id')).to_have_count(1)
        expect(hybrid.get_by_role('button', name='編集', exact=True)).to_have_count(1)
        hybrid.get_by_role('button', name='編集', exact=True).click()
        expect(field('batteryCapacityKwh')).to_have_value('396.8')
        field('batteryCapacityKwh').fill('397.55')
        submit()
        page.reload(wait_until='networkidle')
        bulk()
        expect(samples).to_have_count(4)
        expect(hybrid.locator('.solar-battery-line')).to_contain_text('397.55 kWh')
        new_case_button = frame.locator('#power-demo-main').get_by_role('button', name='＋新規案件起案', exact=True)
        expect(new_case_button).to_have_count(1)
        expect(frame.locator('#power-demo-main .s-title [data-lc-new=power]')).to_be_visible()
        expect(workspace.get_by_role('button', name='新設を入力', exact=True)).to_have_count(0)
        new_case_button.click()
        expect(dialog.get_by_role('heading', name='基本情報・設備（新設）')).to_be_visible()
        assert options('applicationType') == ['選択してください', 'FIT', 'FIP', '非FIT']
        assert options('caseType') == ['未登録', '既設案件', '新規案件', 'EPC案件', '権利譲渡案件', '申請依頼案件']
        business_options = ['未登録', '特高太陽光', '高圧太陽光', '低圧太陽光', '特高太陽光・蓄電併設', '高圧太陽光・蓄電併設', '低圧太陽光・蓄電併設']
        assert options('businessType') == ['太陽光', '太陽光（蓄電併設）']
        close()

        groups.select_option('existing')
        assert workspace.locator('th').all_text_contents()[2:] == [
            '事業種別', '申請区分', '案件住所', '案件名称', '認定名義', '設備認定ID', '設備認定日', '単価', '連系日',
            '運転開始日', '接続契約締結日', 'PCS型式', '台数', '発電出力', '太陽光型式', 'パネル枚数', '太陽電池の合計出力']
        p_case = case('P-00005')
        expect(header).to_have_count(1)
        expect(header).to_have_text('既設案件を検索・編集')
        expect(new_case_button).to_have_count(0)
        expect(workspace.locator('.pw-toolbar button')).to_have_count(0)
        before_search = cases()
        search('P-00005')
        assert cases() == before_search
        expect(dialog.locator('[data-solar-direct], #solar-confirm-no-match')).to_have_count(0)
        open_result(p_case)
        fill(pcsModel='ヘッダーから追記')
        submit()
        assert len(cases()) == initial_count
        assert case('P-00005')['power']['solarExisting']['pcsModel'] == 'ヘッダーから追記'

        groups.select_option('new')
        expect(header).to_have_count(1)
        expect(new_case_button).to_have_count(1)
        expect(workspace.locator('.pw-toolbar button')).to_have_count(0)
        new_case_button.click()
        expect(dialog.get_by_role('heading', name='基本情報・設備（新設）')).to_be_visible()
        print('PASS new → existing → new switches the only header button and preserves P-00005 when appending')
        fill(name=p_case['name'])
        field('caseType').select_option('existing')
        expect(dialog.locator('#lc-submit')).to_have_text('既設案件を検索・編集')
        before_numbers = {s.get('baseNumber', s['id']) for s in cases()}
        submit(False)
        expect(field('query')).to_have_value(p_case['name'])
        open_result(p_case)  # Legal department sample, absent from the initial power list.
        assert options('applicationType') == ['未登録', 'FIT', 'FIP']
        assert options('equipmentType') == business_options
        expect(field('name')).to_have_value(p_case['name'])
        field('applicationType').select_option('FIT')
        fill(certificationId='DEMO-00005', pcsModel='PCS-E5', pcsCount='2')
        submit()
        assert len(cases()) == initial_count
        assert {s.get('baseNumber', s['id']) for s in cases()} == before_numbers
        assert case('P-00005')['power']['solarExisting']['pcsModel'] == 'PCS-E5'
        print('PASS ① choosing existing in the new form searches and appends to the same P without issuing G or increasing case count')

        groups.select_option('new')
        new_case_button.click()
        field('caseType').select_option('existing')
        fill(name='瀬戸内東管理設備', address='架空県瀬戸内市海辺町8番')
        submit(False)
        expect(field('query')).to_have_value('瀬戸内東管理設備')
        expect(dialog.locator('#solar-search-results')).to_contain_text('設定 → マスター管理 → 太陽光の既設案件')
        expect(dialog.get_by_role('button', name='未登録の自社正式案件を登録')).to_have_count(0)
        assert len(cases()) == initial_count
        close()
        start_direct()
        fill(name='瀬戸内東管理設備', address='架空県瀬戸内市海辺町8番', certificationHolder='運営法人A')
        submit(False)
        expect(dialog.locator('#lc-error')).to_contain_text('自社の未登録の正式案件')
        assert len(cases()) == initial_count
        dialog.locator('#solar-confirm-formal').check()
        submit()
        assert len(cases()) == initial_count + 1
        direct = next(s for s in cases() if s['name'] == '瀬戸内東管理設備')
        number = direct['formalNumber']
        expect(master.locator('#solar-master-rows')).to_contain_text(number)
        assert direct['origin'] == 'settings'
        assert number.startswith('P-') and direct['power']['solarExisting']['certificationDate'] == ''
        assert direct['power']['solarExisting']['operationDate'] == '' and 'intake' not in direct['power']
        page.reload(wait_until='networkidle')
        bulk('existing')
        edit(case(number), 'existing')
        expect(field('certificationHolder')).to_have_value('運営法人A')
        fill(certificationDate='2025-04-01', operationDate='2025-07-15')
        submit()
        assert case(number)['power']['solarExisting']['operationDate'] == '2025-07-15'
        assert len(cases()) == initial_count + 1
        open_master()
        master.locator('#solar-master-query').fill(number)
        expect(master.locator('#solar-master-rows tr')).to_have_count(1)
        master.get_by_role('button', name='編集', exact=True).click()
        expect(field('operationDate')).to_have_value('2025-07-15')
        close()
        master.locator('#solar-master-query').fill('該当なし試験')
        expect(master.locator('#solar-master-rows')).to_contain_text('条件に一致する既設案件はありません')
        master.locator('#solar-master-query').fill('')
        bulk()
        print('PASS direct formal registration with blank dates, reload, and later editing')

        groups.select_option('new')
        new_case_button.click()
        fill(name='白岳北テスト設備', address='架空県白岳北市山の上10番', certificationId='ｄｅｍｏ-００００５')
        submit(False)
        expect(dialog.locator('#lc-error')).to_contain_text('設備認定IDが別案件と一致')
        expect(dialog.get_by_role('button', name='既存案件を開く')).to_be_visible()
        assert len(cases()) == initial_count + 1
        open_result(p_case)
        expect(field('pcsModel')).to_have_value('PCS-E5')
        close()

        new_case_button.click()
        field('applicationType').select_option('非FIT')
        fill(name='白岳北テスト設備', address='架空県白岳北市山の上10番', certificationId='SOLAR-G-DEMO',
             applicantName='新設申請名義デモ', acCapacityKw='42.5', solarCapacityKw='61.25')
        submit()
        new_case = next(s for s in cases() if s['name'] == '白岳北テスト設備')
        original = new_case['power']['intake']
        original_application = new_case['power']['values']
        assert original['solarCapacityKw'] == 61.25
        groups.select_option('existing')
        start_direct()
        fill(name='独立検証北原', address='架空県大町市砂浜1番', certificationId='SOLAR-G-DEMO')
        dialog.locator('#solar-confirm-formal').check()
        submit(False)
        expect(dialog.locator('#lc-error')).to_contain_text('設備認定IDが別案件と一致')
        assert len(cases()) == initial_count + 2
        close()

        start_direct()
        fill(name='白岳北テスト設備改', address='架空県白岳北市山の上11番')
        dialog.locator('#solar-confirm-formal').check()
        submit(False)
        expect(dialog.locator('#lc-error')).to_contain_text('候補から既存案件を開くか')
        dialog.locator('#solar-confirm-separate').check()
        fill(address='架空県白岳北市山の上12番')
        expect(dialog.locator('#solar-confirm-separate')).not_to_be_checked()
        dialog.locator('#solar-confirm-separate').check()
        submit()
        assert len(cases()) == initial_count + 3  # A second blank ID is allowed.
        bulk()
        print('PASS exact IDs blocked in both directions, similar candidates require confirmation, blank IDs are allowed')

        groups.select_option('new')
        edit(new_case, 'new')
        field('caseType').select_option('existing')
        expect(dialog.locator('#lc-submit')).to_have_text('同じ案件に既設情報を追記')
        submit(False)
        expect(field('name')).to_have_value(new_case['name'])
        expect(field('address')).to_have_value(new_case['common']['address'])
        expect(field('certificationId')).to_have_value('SOLAR-G-DEMO')
        expect(field('applicationType')).to_have_value('')  # Non-FIT remains in the new application.
        fill(operationDate='2026-08-03')
        submit()
        converted = case(new_case['baseNumber'])
        assert len(cases()) == initial_count + 3 and converted['internalId'] == new_case['internalId']
        assert converted['power']['intake'] == original and converted['power']['values'] == original_application
        assert converted['power']['solarNew']['applicationType'] == '非FIT'
        edit(converted, 'existing')
        expect(field('operationDate')).to_have_value('2026-08-03')
        fill(operationDate='')
        submit()  # Correct a date or record an existing installation with unknown operation date.
        assert case(new_case['baseNumber'])['power']['solarExisting']['operationDate'] == ''
        assert len(cases()) == initial_count + 3
        print('PASS same case during operation or correction; inherited identity and preserved application; self excluded from duplicates')

        frame.locator('[data-page=maintenance]').click()
        frame.locator('[data-maintenance-new]').click()
        dialog.locator('#mt-business').select_option('solar')
        for key, value in {'lc-name': '架空単独保守南部', 'lc-prefecture': '架空県', 'lc-city': '南部市',
                           'lc-mt-party': '受託確認先'}.items():
            dialog.locator('#' + key).fill(value)
        dialog.locator('#mt-operator').select_option(label='保守デモ担当A')
        submit()
        maintenance = next(s for s in cases() if s['name'] == '架空単独保守南部')
        assert maintenance['baseNumber'].startswith('M-')
        bulk('existing')
        search(maintenance['baseNumber'])
        open_result(maintenance)
        fill(panelModel='パネルM', panelCount='12')
        submit()
        updated = case(maintenance['baseNumber'])
        assert updated['maintenanceOnly'] and not updated.get('formalNumber')
        assert updated['power']['solarExisting']['panelCount'] == 12
        assert len(cases()) == initial_count + 4
        print('PASS maintenance-only equipment appended and retained original M number')

        number = new_case['baseNumber']
        corrected_name = '白岳北試験所'
        corrected_address = '架空県白岳北市山の上15番'
        edit(case(number), 'existing')
        fill(name=corrected_name, address=corrected_address, certificationHolder='既設認定名義デモ',
             certificationId='SOLAR-B-DEMO')
        submit()
        page.reload(wait_until='networkidle')
        for section in ['new', 'existing']:
            bulk(section)
            corrected = case(number)
            expect(row(corrected)).to_contain_text(corrected_name)
            expect(row(corrected)).to_contain_text(corrected_address)
            expect(row(corrected)).not_to_contain_text('山の上10番')
            edit(corrected, section)
            expect(field('name')).to_have_value(corrected_name)
            expect(field('address')).to_have_value(corrected_address)
            expect(field('certificationId')).to_have_value('SOLAR-B-DEMO')
            expect(field('applicantName' if section == 'new' else 'certificationHolder')).to_have_value(
                '新設申請名義デモ' if section == 'new' else '既設認定名義デモ')
            dialog.get_by_text('設備認定IDの変更履歴', exact=True).click()
            expect(dialog.locator('details')).to_contain_text('SOLAR-G-DEMO → SOLAR-B-DEMO')
            close()
        search(corrected_address)
        expect(dialog.locator('#solar-search-results')).to_contain_text(corrected_name)
        expect(dialog.locator('#solar-search-results')).to_contain_text(corrected_address)
        expect(dialog.locator('#solar-search-results')).not_to_contain_text('山の上10番')
        close()
        search('架空県白岳北市山の上10番')
        expect(dialog.locator('#solar-search-results [data-solar-open]')).to_have_count(0)
        close()
        print('PASS ② corrections persist in both lists, both editors and search after reload; legal holders stay separate')

        groups.select_option('new')
        edit(case(number), 'new')
        fill(name='白岳北試験所 東区', address='架空県白岳北市山の上16番')
        submit()
        groups.select_option('existing')
        edit(case(number), 'existing')
        expect(field('name')).to_have_value('白岳北試験所 東区')
        expect(field('address')).to_have_value('架空県白岳北市山の上16番')
        close()

        groups.select_option('new')
        new_case_button.click()
        fill(name='富士南独立設備', address='架空県富士南町朝日1番', certificationId='SOLAR-G-DEMO')
        submit()
        assert len(cases()) == initial_count + 5
        assert any(s.get('power', {}).get('solarCertificationId') == 'SOLAR-G-DEMO' for s in cases())
        new_case_button.click()
        fill(name='船沢西テスト設備', address='架空県船沢西市千代田7番', certificationId='SOLAR-B-DEMO')
        submit(False)
        expect(dialog.locator('#lc-error')).to_contain_text('設備認定IDが別案件と一致')
        expect(dialog.locator('#solar-duplicates')).to_contain_text(number)
        open_result(case(number))
        expect(field('certificationId')).to_have_value('SOLAR-B-DEMO')
        close()
        assert len(cases()) == initial_count + 5
        print('PASS ③ previous ID A was reusable, current ID B blocked registration and opened the existing case')

        page.set_viewport_size({'width': 390, 'height': 844})
        page.reload(wait_until='networkidle')
        bulk('existing')
        edit(case(maintenance['baseNumber']), 'existing')
        expect(field('panelModel')).to_have_value('パネルM')
        fill(panelCount='13')
        submit()
        assert case(maintenance['baseNumber'])['power']['solarExisting']['panelCount'] == 13
        print('PASS saved M equipment reloads and remains editable on a mobile viewport')

        assert not errors, errors
        browser.close()


def run_legacy_upgrade():
    root = Path(__file__).resolve().parents[1]
    current = (root / 'index.html').read_text()
    prior = subprocess.check_output(['git', 'show', 'c3b2e83:index.html'], cwd=root, text=True)
    old_setup = '''
window.seedSolarLegacy=()=>lifecycleTransaction(()=>{
 const s=lifecycleSources().find(c=>c.id==='P-00005'&&lifecycleBusiness(c)==='solar');
 s.powerLinked=true;
 s.name='旧版太陽光10号';
 (s.common||={}).address='架空県旧版市10番';
 s.power={values:{'7':s.name,'追加1':s.common.address},intake:{applicantName:'旧版の申請法人',batteryCapacityKwh:999},
  solarNew:{certificationId:'LEGACY-A',equipmentType:'高圧太陽光・蓄電併設'},
  solarExisting:{name:'旧版太陽光11号',address:'架空県旧版市11番',certificationId:'LEGACY-B',certificationHolder:'旧版の認定法人'},
  history:[{text:'基本情報・設備（既設）を保存'},{text:'基本情報・設備（新設）を保存'}]};
});
'''
    body = fixture(prior, old_setup)
    with server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 1440, 'height': 1050})
        verified_cdn(page)
        page.route(url, lambda route: route.fulfill(body=body, content_type='text/html'))
        page.goto(url, wait_until='networkidle')
        assert page.frames[1].evaluate('() => seedSolarLegacy()')
        body = current
        page.reload(wait_until='networkidle')
        frame = page.frame_locator('#codex-visualization')
        frame.locator('[data-page=power]').click()
        frame.locator('[data-power-business=solar]').click()
        frame.locator('[data-power-tab=bulk]').click()
        workspace = frame.locator('#power-workspace')
        group = workspace.locator('#pin-nonbattery-group')
        row = workspace.locator('[data-solar-row]').filter(has_text='P-00005')
        dialog = frame.locator('#case-lifecycle-dialog')
        for section, name_field, entity in [('new', 'applicantName', '旧版の申請法人'),
                                            ('existing', 'certificationHolder', '旧版の認定法人')]:
            group.select_option(section)
            expect(row).to_contain_text('旧版太陽光11号')
            expect(row).to_contain_text('架空県旧版市11番')
            row.locator('[data-solar-mode=' + section + ']').click()
            expect(dialog.locator('#lc-solar-certificationId')).to_have_value('LEGACY-B')
            expect(dialog.locator('#lc-solar-' + name_field)).to_have_value(entity)
            if section == 'new':
                expect(dialog.locator('#lc-solar-solarCapacityKw')).to_have_value('')
                expect(dialog.locator('#lc-solar-businessType')).to_have_value('太陽光（蓄電併設）')
            dialog.get_by_text('設備認定IDの変更履歴', exact=True).click()
            expect(dialog.locator('details')).to_contain_text('LEGACY-A → LEGACY-B')
            dialog.locator('[data-lc-close]').first.click()
        print('PASS saved data from the previous demo adopts the last saved identity and ID, with prior ID retained in history')
        browser.close()


if __name__ == '__main__':
    run()
    run_legacy_upgrade()
