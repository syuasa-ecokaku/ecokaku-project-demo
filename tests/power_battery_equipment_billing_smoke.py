"""Exercise the battery equipment table and installment billing in Chromium."""
from pathlib import Path
import subprocess

from playwright.sync_api import expect, sync_playwright

from department_notices_smoke import fixture
from power_mock_smoke import server
from verified_cdn import verified_cdn


ROOT = Path(__file__).resolve().parents[1]
INJECT = '''window.batteryBillingTest = {
    cases: lifecycleSources,
    seed: () => lifecycleTransaction(() => {
        const d = powerRecord(powerProjects.find(p => p.id === 'P-00001'));
        delete d.values.burdenPaidAt;
        Object.assign(d.values, {
            '44': 500000, '55': 9000000, '56': '2026-09-01', '57': 3600000,
            burdenDue: '2026-09-30', burdenPlanned: '2026-09-24', burdenProof: '2026-09-26'
        });
        d.accounting['58'] = '2026-09-25';
        for (const key of ['56','57','burdenDue','burdenPlanned','burdenPaidAt','burdenProof']) {
            delete d.na[key];
        }
    })
};'''


def run():
    old = subprocess.check_output(['git', 'show', 'a85a304:index.html'], cwd=ROOT, text=True)
    body = [fixture(old, INJECT)]
    with server() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 1440, 'height': 1050})
        page.set_default_timeout(10000)
        verified_cdn(page)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route(url, lambda route: route.fulfill(body=body[0], content_type='text/html'))
        page.goto(url, wait_until='networkidle')
        frame = page.frame_locator('#codex-visualization')
        workspace = frame.locator('#power-workspace')
        scroll = workspace.locator('#power-bulk-scroll')
        row = scroll.locator('[data-power-bulk-row="P-00001"]')
        panel = scroll.locator('[data-sb-detail="P-00001"]')
        count = row.locator('[data-sb-count]')
        toggle = row.locator('[data-sb-toggle]')
        confirm = frame.locator('.sb-dialog')
        save_button = workspace.locator('[data-power-action=saveAll]')
        cancel = workspace.locator('[data-power-action=cancelAll]')

        def app():
            expect(frame.locator('#power-workspace')).to_be_attached()
            srcdoc = page.locator('#codex-visualization').element_handle().content_frame()
            srcdoc.wait_for_function('() => !!window.batteryBillingTest')
            return srcdoc

        def record():
            return app().evaluate(
                '() => batteryBillingTest.cases().find(c => c.id === "P-00001")')

        def stage(name):
            workspace.locator('#power-bulk-stage').select_option(name)

        def open_input(name):
            frame.locator('[data-page=power]').click()
            workspace.locator('[data-power-tab=bulk]').click()
            stage(name)

        def bill(key):
            return panel.locator(f'[data-power-field="{key}"]')

        def save():
            save_button.click()
            expect(workspace.locator('#power-message')).to_contain_text('ブラウザー内に保存しました')
            expect(frame.locator('.lc-busy')).to_be_hidden()

        assert app().evaluate('() => batteryBillingTest.seed()')
        before = record()
        body[0] = fixture((ROOT / 'index.html').read_text(), INJECT)
        page.reload(wait_until='networkidle')
        assert record() == before

        open_input('basic')
        expect(scroll.locator('thead tr')).to_have_count(2)
        assert 'FIT' not in scroll.locator('thead').inner_text()
        pin = row.locator('.pw-pin-id')
        initial_x = pin.bounding_box()['x']
        scroll.evaluate('(el) => el.scrollLeft = 800')
        assert scroll.evaluate('(el) => el.scrollLeft') > 0
        assert abs(pin.bounding_box()['x'] - initial_x) < 2
        expect(row.locator('[data-power-equipment-unit="kW"]')).to_have_text('1,999 kW')
        dc = row.locator('[data-pin-field=batteryCapacityKwh]')
        old_dc = dc.input_value()
        dc.fill('12345.67')
        dc.press('Tab')
        expect(row.locator('[data-power-equipment-unit="kWh"]')).to_have_text('12,345.67 kWh')
        cancel.click()
        expect(dc).to_have_value(old_dc)
        dc.fill('12345.67')
        row.locator('[data-pin-equipment]').first.click()
        equipment = frame.locator('#pin-equipment-dialog')
        for group, prefix in [('batteryModels', 'BAT'), ('pcsModels', 'PCS')]:
            models = equipment.locator(f'[data-pin-models={group}]')
            models.locator('[data-pin-row-add]').click()
            new_row = models.locator('[data-pin-row]').last
            new_row.locator('[data-pin-model=model]').fill(f'{prefix}-追加')
            new_row.locator('[data-pin-model=qty]').fill('1234')
        equipment.locator('[data-pin-equipment-apply]').click()
        expect(equipment).to_be_hidden()
        cells = row.locator('[data-pin-equipment]')
        expect(cells.nth(0)).to_contain_text('BAT-追加')
        expect(cells.nth(1)).to_contain_text('1,234 台')
        expect(cells.nth(2)).to_contain_text('PCS-追加')
        expect(cells.nth(3)).to_contain_text('1,234 台')
        save()
        page.reload(wait_until='networkidle')
        open_input('basic')
        expect(dc).to_have_value('12345.67')
        expect(cells.nth(0)).to_contain_text('BAT-追加')
        expect(cells.nth(2)).to_contain_text('PCS-追加')
        assert record()['internalId'] == before['internalId']
        assert record()['power']['accounting'] == before['power']['accounting']

        stage('main')
        workspace.locator('[data-sb-jump=end]').click()
        expect(count).to_have_value('1')
        toggle.click()
        for key, value in {
            '56': '2026-09-01', '57': '3600000', 'burdenDue': '2026-09-30',
            'burdenPlanned': '2026-09-24', 'burdenPaidAt': '2026-09-25', 'burdenProof': '2026-09-26',
        }.items():
            expect(bill(key)).to_have_value(value)
        expect(panel.locator('.sb-state')).to_have_text(['支払済'])
        expect(row.locator('[data-sb-left]')).to_have_text('要確認')
        expect(panel.locator('.sb-warning')).to_contain_text('保証金の充当額を確認')
        row.locator('[data-power-field="44"]').fill('')
        for rounds in range(2, 6):
            count.select_option(str(rounds))
            expect(panel.locator('[data-sb-round]')).to_have_count(rounds)
            values = panel.locator(f'[data-sb-round="{rounds}"] [data-power-field]')
            assert values.evaluate_all('(els) => els.map(el => el.value)') == [''] * 6
        bill('bill2_56').fill('2026-11-01')
        bill('bill2_57').fill('1.5')
        save_button.click()
        expect(workspace.locator('.pw-errors')).to_contain_text('円単位の整数')
        assert record()['power']['values'].get('burdenCount', '1') == '1'
        bill('bill2_57').fill('2400000')
        bill('bill5_burdenProof').fill('2026-12-29')
        panel.locator('[data-power-na="bill4_burdenPlanned"]').check()
        expect(bill('bill4_burdenPlanned')).to_be_disabled()
        expect(row.locator('[data-sb-received]')).to_have_text('2 / 5')
        expect(row.locator('[data-sb-amount]')).to_have_text('6,000,000 円')
        expect(row.locator('[data-sb-left]')).to_have_text('3,000,000 円')
        toggle.click()
        expect(panel).to_have_count(0)
        save()
        page.reload(wait_until='networkidle')
        open_input('main')
        expect(count).to_have_value('5')
        toggle.click()
        expect(bill('bill2_57')).to_have_value('2400000')
        expect(bill('bill5_burdenProof')).to_have_value('2026-12-29')
        expect(bill('bill4_burdenPlanned')).to_be_disabled()
        count.select_option('1')
        expect(confirm).to_contain_text('第2回・第4回・第5回')
        confirm.locator('[value=cancel]').click()
        expect(count).to_have_value('5')
        count.select_option('1')
        confirm.locator('[value=remove]').click()
        expect(count).to_have_value('1')
        cancel.click()
        expect(count).to_have_value('5')
        expect(bill('bill2_57')).to_have_value('2400000')
        count.select_option('1')
        confirm.locator('[value=remove]').click()
        expect(count).to_have_value('1')
        save()
        saved = record()['power']
        assert saved['values']['57'] == 3600000
        assert saved['accounting'] == before['power']['accounting']
        assert not any(k.startswith('bill') for k in [*saved['values'], *saved['na']])
        assert not errors, errors
        browser.close()
        print('PASS battery equipment editing and legacy invoice data, five rounds, validation, reduction and reload')


if __name__ == '__main__':
    run()
