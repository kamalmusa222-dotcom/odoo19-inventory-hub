from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .product_product import ABC_CLASSES


class StockAdvCyclePlan(models.Model):
    _name = 'stock.adv.cycle.plan'
    _description = 'Cycle Count Plan'
    _inherit = ['mail.thread']
    _order = 'next_date, id'

    name = fields.Char(required=True, tracking=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    warehouse_id = fields.Many2one('stock.warehouse', required=True, check_company=True, tracking=True,
                                   default=lambda self: self.env['stock.warehouse'].search(
                                       [('company_id', '=', self.env.company.id)], limit=1))
    location_ids = fields.Many2many(
        'stock.location', string='Locations', check_company=True,
        domain="[('usage', '=', 'internal'), ('warehouse_id', '=', warehouse_id)]",
        help='Leave empty to count the whole warehouse stock location.')
    abc_classes = fields.Selection(
        [('all', 'All Products'), ('a', 'A only'), ('ab', 'A and B'), ('b', 'B only'), ('c', 'C only')],
        string='ABC Filter', default='all', required=True)
    categ_ids = fields.Many2many('product.category', string='Product Categories')
    max_lines = fields.Integer('Max Lines per Count', default=0,
                               help='Limit each session to this many quants (oldest counted first). 0 = no limit.')
    interval_days = fields.Integer('Repeat Every (days)', default=30, required=True, tracking=True)
    next_date = fields.Date('Next Count', default=fields.Date.context_today, required=True, tracking=True)
    last_date = fields.Date('Last Count', readonly=True)
    user_id = fields.Many2one('res.users', 'Counter', default=lambda self: self.env.user,
                              domain="[('share', '=', False)]")
    blind_count = fields.Boolean('Blind Count', default=True,
                                 help='Hide the theoretical quantity from counters who are not inventory managers.')
    count_ids = fields.One2many('stock.adv.count', 'plan_id', string='Counts')
    count_count = fields.Integer(compute='_compute_count_stats', string='Count Sessions')
    accuracy = fields.Float(compute='_compute_count_stats', string='Avg. Accuracy (%)', digits=(16, 1))

    _interval_positive = models.Constraint('CHECK(interval_days > 0)', 'The interval must be positive.')

    @api.depends('count_ids.state', 'count_ids.accuracy')
    def _compute_count_stats(self):
        for plan in self:
            done = plan.count_ids.filtered(lambda c: c.state == 'done')
            plan.count_count = len(plan.count_ids)
            plan.accuracy = sum(done.mapped('accuracy')) / len(done) if done else 0.0

    def _get_quant_domain(self):
        self.ensure_one()
        locations = self.location_ids or self.warehouse_id.lot_stock_id
        domain = [('location_id', 'child_of', locations.ids), ('location_id.usage', '=', 'internal'),
                  ('product_id.is_storable', '=', True), ('company_id', '=', self.company_id.id)]
        if self.categ_ids:
            domain.append(('product_id.categ_id', 'child_of', self.categ_ids.ids))
        classes = {'a': ['a'], 'ab': ['a', 'b'], 'b': ['b'], 'c': ['c']}.get(self.abc_classes)
        if classes:
            products = self.env['product.product'].with_company(self.company_id).search(
                [('stock_adv_abc', 'in', classes)])
            domain.append(('product_id', 'in', products.ids))
        return domain

    def action_generate_count(self):
        counts = self.env['stock.adv.count']
        for plan in self:
            quants = self.env['stock.quant'].search(
                plan._get_quant_domain(), order='inventory_date asc, id asc', limit=plan.max_lines or None)
            if not quants:
                raise UserError(_('Plan "%s" found no stock to count.', plan.name))
            count = counts.create({
                'plan_id': plan.id,
                'company_id': plan.company_id.id,
                'warehouse_id': plan.warehouse_id.id,
                'location_ids': [fields.Command.set((plan.location_ids or plan.warehouse_id.lot_stock_id).ids)],
                'user_id': plan.user_id.id,
                'blind_count': plan.blind_count,
            })
            count._add_quants(quants)
            plan.write({
                'last_date': fields.Date.context_today(plan),
                'next_date': fields.Date.context_today(plan) + timedelta(days=plan.interval_days),
            })
            if plan.user_id:
                count.activity_schedule('mail.mail_activity_data_todo', user_id=plan.user_id.id,
                                        summary=_('Cycle count %s', count.name))
            counts |= count
        if len(counts) == 1:
            return counts.get_formview_action()
        return {'type': 'ir.actions.act_window_close'}

    def action_view_counts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('stock_advanced.action_stock_adv_count')
        action['domain'] = [('plan_id', '=', self.id)]
        action['context'] = {'default_plan_id': self.id}
        return action

    @api.model
    def _cron_stock_adv_cycle_plans(self):
        plans = self.search([('next_date', '<=', fields.Date.context_today(self))])
        for plan in plans:
            try:
                with self.env.cr.savepoint():
                    plan.with_company(plan.company_id).action_generate_count()
            except UserError:
                plan.next_date = fields.Date.context_today(plan) + timedelta(days=plan.interval_days)
