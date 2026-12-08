"""Solar workbook registration and duplicate checks in Chromium."""
from pathlib import Path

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
            workspace.locator('[data-solar-find]').click()
            expect(dialog.locator('[data-solar-direct]')).to_have_count(0)
            field('query').fill(query)
            dialog.locator('[data-solar-search]').click()

        def open_result(source):
            dialog.locator('[data-solar-open="' + source['internalId'] + '"]').click()

        def row(source):
            return workspace.locator('[data-solar-row="' + source['internalId'] + '"]')

        def edit(source, mode):
            row(source).locator('[data-solar-mode=' + mode + ']').click()

        def start_direct(query):
            search(query)
            dialog.locator('[data-solar-direct]').click()

        initial_count = len(cases())
        bulk()
        assert groups.locator('option').all_text_contents() == ['基本情報・設備（新設）', '基本情報・設備（既設）']
        assert workspace.locator('th').all_text_contents()[2:] == [
            '起案区分', '申請区分', '事業種別', '案件名称', '担当者', '案件住所', '地目', '地積', '申請名義',
            'AC発電出力', 'DC太陽光容量', '蓄電型式', '台数', 'PCS型式', '台数', '仲介・紹介者']
        workspace.locator('[data-solar-new]').click()
        assert options('applicationType') == ['未登録', 'FIT', 'FIP', '非FIT']
        assert options('caseType') == ['未登録', '既設案件', '新規案件', 'EPC案件', '権利譲渡案件', '申請依頼案件']
        business_options = ['未登録', '特高太陽光', '高圧太陽光', '低圧太陽光', '特高太陽光・蓄電併設', '高圧太陽光・蓄電併設', '低圧太陽光・蓄電併設']
        assert options('equipmentType') == business_options
        close()

        groups.select_option('existing')
        assert workspace.locator('th').all_text_contents()[2:] == [
            '事業種別', '申請区分', '案件住所', '案件名称', '認定名義', '設備認定ID', '設備認定日', '単価', '連系日',
            '運転開始日', '接続契約締結日', 'PCS型式', '台数', '発電出力', '太陽光型式', 'パネル枚数', '太陽電池の合計出力']
        p_case = case('P-00005')
        search('P-00005')  # Legal department sample, absent from the initial power list.
        open_result(p_case)
        assert options('applicationType') == ['未登録', 'FIT', 'FIP']
        assert options('equipmentType') == business_options
        expect(field('name')).to_have_value(p_case['name'])
        field('applicationType').select_option('FIT')
        fill(certificationId='DEMO-00005', pcsModel='PCS-E5', pcsCount='2')
        submit()
        assert len(cases()) == initial_count
        assert case('P-00005')['power']['solarExisting']['pcsModel'] == 'PCS-E5'
        print('PASS matched other-department P and appended equipment under the same number')

        start_direct('瀬戸内東管理設備')
        fill(name='瀬戸内東管理設備', address='架空県瀬戸内市海辺町8番', certificationHolder='運営法人A')
        submit(False)
        expect(dialog.locator('#lc-error')).to_contain_text('自社の未登録の正式案件')
        assert len(cases()) == initial_count
        dialog.locator('#solar-confirm-formal').check()
        submit()
        assert len(cases()) == initial_count + 1
        direct = next(s for s in cases() if s['name'] == '瀬戸内東管理設備')
        number = direct['formalNumber']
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
        print('PASS direct formal registration with blank dates, reload, and later editing')

        groups.select_option('new')
        workspace.locator('[data-solar-new]').click()
        fill(name='白岳北テスト設備', address='架空県白岳北市山の上10番', certificationId='ｄｅｍｏ-００００５')
        submit(False)
        expect(dialog.locator('#lc-error')).to_contain_text('設備認定IDが別案件と一致')
        expect(dialog.get_by_role('button', name='既存案件を開く')).to_be_visible()
        assert len(cases()) == initial_count + 1
        open_result(p_case)
        expect(field('pcsModel')).to_have_value('PCS-E5')
        close()

        workspace.locator('[data-solar-new]').click()
        field('applicationType').select_option('非FIT')
        fill(name='白岳北テスト設備', address='架空県白岳北市山の上10番', certificationId='SOLAR-G-DEMO',
             applicantName='新設申請名義デモ', acCapacityKw='42.5', solarCapacityKw='61.25')
        submit()
        new_case = next(s for s in cases() if s['name'] == '白岳北テスト設備')
        original = new_case['power']['intake']
        original_application = new_case['power']['values']
        assert original['solarCapacityKw'] == 61.25
        groups.select_option('existing')
        start_direct('無関係の試験検索')
        fill(name='独立検証北原', address='架空県大町市砂浜1番', certificationId='SOLAR-G-DEMO')
        dialog.locator('#solar-confirm-formal').check()
        submit(False)
        expect(dialog.locator('#lc-error')).to_contain_text('設備認定IDが別案件と一致')
        assert len(cases()) == initial_count + 2
        close()

        start_direct('白岳北テスト設備改')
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
        print('PASS exact IDs blocked in both directions, similar candidates require confirmation, blank IDs are allowed')

        groups.select_option('new')
        edit(new_case, 'existing')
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


if __name__ == '__main__':
    run()
