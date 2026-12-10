from datetime import timedelta

from odoo import fields
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestStockAdvanced(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.stock = cls.warehouse.lot_stock_id
        cls.customer = cls.env.ref('stock.stock_location_customers')
        cls.product = cls.env['product.product'].create({
            'name': 'Adv Widget', 'is_storable': True, 'standard_price': 10.0, 'barcode': 'ADV-0001',
        })
        cls.product2 = cls.env['product.product'].create({
            'name': 'Adv Bolt', 'is_storable': True, 'standard_price': 1.0,
        })
        cls.env['stock.quant']._update_available_quantity(cls.product, cls.stock, 100)
        cls.env['stock.quant']._update_available_quantity(cls.product2, cls.stock, 50)
        cls.dest = cls.env['stock.location'].create({
            'name': 'Workshop', 'usage': 'internal', 'location_id': cls.warehouse.view_location_id.id,
        })

    def _deliver(self, product, qty):
        move = self.env['stock.move'].create({
            'product_id': product.id, 'product_uom_qty': qty, 'product_uom': product.uom_id.id,
            'location_id': self.stock.id, 'location_dest_id': self.customer.id,
        })
        move._action_confirm()
        move._action_assign()
        move.quantity = qty
        move.picked = True
        move._action_done()
        return move

    def test_classification_and_forecast(self):
        self._deliver(self.product, 60)
        self._deliver(self.product2, 5)
        Product = self.env['product.product']
        Product._stock_adv_classify(self.env.company, days=90)
        self.assertEqual(self.product.stock_adv_abc, 'a')
        self.assertGreater(self.product.stock_adv_usage_value, self.product2.stock_adv_usage_value)

        self.env['stock.adv.forecast']._stock_adv_compute(self.warehouse)
        row = self.env['stock.adv.forecast'].search(
            [('product_id', '=', self.product.id), ('warehouse_id', '=', self.warehouse.id)])
        self.assertEqual(len(row), 1)
        self.assertAlmostEqual(row.qty_on_hand, 40)
        self.assertAlmostEqual(row.daily_usage, 60 / self.env.company.stock_adv_history_days, places=3)
        row.action_apply_orderpoints()
        self.assertTrue(row.orderpoint_id)
        self.assertAlmostEqual(row.orderpoint_id.product_min_qty, row.reorder_point)

    def test_count_with_barcode_and_apply(self):
        count = self.env['stock.adv.count'].create({'warehouse_id': self.warehouse.id, 'blind_count': False})
        count.action_start()
        self.assertEqual(count.state, 'in_progress')
        line = count.line_ids.filtered(lambda l: l.product_id == self.product)
        self.assertAlmostEqual(line.theoretical_qty, 100)
        with Form(count) as form:
            for _i in range(3):
                form.barcode_input = 'ADV-0001'
        line = count.line_ids.filtered(lambda l: l.product_id == self.product)
        self.assertEqual(line.counted_qty, 3)
        self.assertTrue(line.counted)
        line.counted_qty = 95
        self.assertAlmostEqual(count.diff_value, -50)
        count.action_submit()  # admin is manager: applied directly
        self.assertEqual(count.state, 'done')
        self.assertEqual(self.product.with_context(location=self.stock.id).qty_available, 95)
        self.assertEqual(self.product2.with_context(location=self.stock.id).qty_available, 50,
                         'uncounted lines must not change stock')
        self.assertEqual(count.accuracy, 0.0)

    def test_count_approval_for_simple_user(self):
        user = self.env['res.users'].create({
            'name': 'Counter', 'login': 'adv_counter',
            'group_ids': [(6, 0, [self.env.ref('stock.group_stock_user').id])],
        })
        count = self.env['stock.adv.count'].with_user(user).create({'warehouse_id': self.warehouse.id})
        count.action_start()
        self.assertFalse(count.show_theoretical, 'blind count hides theoretical qty')
        count.line_ids.filtered(lambda l: l.product_id == self.product2).write({'counted_qty': 49, 'counted': True})
        count.action_submit()
        self.assertEqual(count.state, 'to_approve')
        count.with_user(self.env.user).action_approve()
        self.assertEqual(count.state, 'done')
        self.assertEqual(self.product2.with_context(location=self.stock.id).qty_available, 49)

    def test_cycle_plan_generates_count(self):
        plan = self.env['stock.adv.cycle.plan'].create({
            'name': 'Monthly', 'warehouse_id': self.warehouse.id, 'interval_days': 30,
            'next_date': fields.Date.today() - timedelta(days=1),
        })
        plan._cron_stock_adv_cycle_plans()
        self.assertEqual(plan.count_count, 1)
        self.assertEqual(plan.next_date, fields.Date.today() + timedelta(days=30))
        self.assertTrue(plan.count_ids.line_ids)

    def test_request_flow(self):
        employee = self.env['res.users'].create({
            'name': 'Employee', 'login': 'adv_employee',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        request = self.env['stock.adv.request'].with_user(employee).create({
            'warehouse_id': self.warehouse.id,
            'location_dest_id': self.dest.id,
            'line_ids': [(0, 0, {'product_id': self.product.id, 'qty': 7})],
        })
        self.assertEqual(request.line_ids.qty_available, 100)
        request.action_submit()
        self.assertEqual(request.state, 'submitted')
        other = self.env['res.users'].create({
            'name': 'Other', 'login': 'adv_other', 'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        self.assertFalse(self.env['stock.adv.request'].with_user(other).search([('id', '=', request.id)]))

        request = request.with_user(self.env.user)
        request.action_approve()
        self.assertEqual(request.state, 'approved')
        picking = request.picking_ids
        self.assertEqual(len(picking), 1)
        self.assertEqual(picking.state, 'assigned')
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertEqual(request.state, 'done')
        self.assertEqual(request.line_ids.qty_done, 7)

    def test_request_reject(self):
        request = self.env['stock.adv.request'].create({
            'warehouse_id': self.warehouse.id, 'location_dest_id': self.dest.id,
            'line_ids': [(0, 0, {'product_id': self.product.id, 'qty': 1})],
        })
        request.action_submit()
        wizard = self.env['stock.adv.reject.wizard'].create({'request_ids': request.ids, 'reason': 'No budget'})
        wizard.action_reject()
        self.assertEqual(request.state, 'rejected')
        self.assertEqual(request.rejection_reason, 'No budget')

    def test_aging_and_dashboard(self):
        rows = self.env['stock.adv.aging.report'].search([('product_id', '=', self.product.id)])
        self.assertTrue(rows)
        self.assertEqual(rows[0].age_bucket, '0_30')
        data = self.env['stock.adv.dashboard'].get_dashboard_data()
        self.assertTrue(data['is_manager'])
        self.assertGreater(data['kpis']['stock_value'], 0)
        self.assertTrue(data['sections'])
        employee = self.env['res.users'].create({
            'name': 'Emp2', 'login': 'adv_emp2', 'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        data = self.env['stock.adv.dashboard'].with_user(employee).get_dashboard_data()
        self.assertFalse(data['is_user'])
        self.assertEqual([s['items'][0]['label'] for s in data['sections']][:1], ['My Requests'])
