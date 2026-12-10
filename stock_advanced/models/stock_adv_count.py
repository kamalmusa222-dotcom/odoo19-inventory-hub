from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class StockAdvCount(models.Model):
    _name = 'stock.adv.count'
    _description = 'Cycle Count Session'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(default=lambda self: _('New'), readonly=True, copy=False)
    plan_id = fields.Many2one('stock.adv.cycle.plan', 'Plan', readonly=True, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    warehouse_id = fields.Many2one('stock.warehouse', required=True, check_company=True,
                                   default=lambda self: self.env['stock.warehouse'].search(
                                       [('company_id', '=', self.env.company.id)], limit=1))
    location_ids = fields.Many2many('stock.location', string='Locations', check_company=True,
                                    domain="[('usage', '=', 'internal'), ('warehouse_id', '=', warehouse_id)]")
    date = fields.Date(default=fields.Date.context_today, required=True)
    user_id = fields.Many2one('res.users', 'Counter', default=lambda self: self.env.user, tracking=True,
                              domain="[('share', '=', False)]")
    approved_by_id = fields.Many2one('res.users', 'Approved By', readonly=True, copy=False)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('in_progress', 'Counting'),
        ('to_approve', 'To Approve'),
        ('done', 'Done'),
        ('cancel', 'Cancelled'),
    ], default='draft', tracking=True, copy=False, index=True)
    blind_count = fields.Boolean('Blind Count', default=True)
    show_theoretical = fields.Boolean(compute='_compute_show_theoretical')
    line_ids = fields.One2many('stock.adv.count.line', 'count_id', string='Lines', copy=True)
    barcode_input = fields.Char('Scan Barcode', store=False,
                                help='Scan a product or lot barcode to add 1 to its counted quantity.')
    line_count = fields.Integer(compute='_compute_line_stats', string='Lines Count')
    counted_count = fields.Integer(compute='_compute_line_stats', string='Counted Lines')
    diff_count = fields.Integer(compute='_compute_line_stats', string='Lines with Difference')
    diff_value = fields.Monetary(compute='_compute_totals', string='Net Value Difference', store=True)
    abs_diff_value = fields.Monetary(compute='_compute_totals', string='Absolute Value Difference', store=True)
    accuracy = fields.Float(compute='_compute_totals', string='Accuracy (%)', digits=(16, 1), store=True,
                            aggregator='avg')
    notes = fields.Html()

    @api.depends_context('uid')
    @api.depends('blind_count', 'state')
    def _compute_show_theoretical(self):
        is_manager = self.env.user.has_group('stock.group_stock_manager')
        for count in self:
            count.show_theoretical = is_manager or not count.blind_count or count.state in ('to_approve', 'done')

    @api.depends('line_ids.counted', 'line_ids.diff_qty')
    def _compute_line_stats(self):
        for count in self:
            counted = count.line_ids.filtered('counted')
            count.line_count = len(count.line_ids)
            count.counted_count = len(counted)
            count.diff_count = len(counted.filtered(lambda l: l.product_uom_id.compare(l.diff_qty, 0) != 0))

    @api.depends('line_ids.counted', 'line_ids.diff_qty', 'line_ids.diff_value')
    def _compute_totals(self):
        for count in self:
            counted = count.line_ids.filtered('counted')
            diff = counted.filtered(lambda l: l.product_uom_id.compare(l.diff_qty, 0) != 0)
            count.diff_value = sum(counted.mapped('diff_value'))
            count.abs_diff_value = sum(abs(v) for v in counted.mapped('diff_value'))
            count.accuracy = (len(counted) - len(diff)) / len(counted) * 100 if counted else 0.0

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('stock.adv.count') or _('New')
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Lines
    # ------------------------------------------------------------------
    def _add_quants(self, quants):
        self.ensure_one()
        existing = {(l.product_id.id, l.location_id.id, l.lot_id.id) for l in self.line_ids}
        cmds = []
        for quant in quants:
            if quant.package_id or quant.owner_id:
                continue  # packed/consigned stock is counted with the standard tools
            key = (quant.product_id.id, quant.location_id.id, quant.lot_id.id)
            if key in existing:
                continue
            existing.add(key)
            cmds.append(Command.create({
                'product_id': quant.product_id.id,
                'location_id': quant.location_id.id,
                'lot_id': quant.lot_id.id,
                'theoretical_qty': quant.quantity,
            }))
        self.line_ids = cmds

    def action_load_stock(self):
        for count in self:
            locations = count.location_ids or count.warehouse_id.lot_stock_id
            quants = self.env['stock.quant'].search([
                ('location_id', 'child_of', locations.ids), ('location_id.usage', '=', 'internal'),
                ('product_id.is_storable', '=', True), ('company_id', '=', count.company_id.id),
            ])
            count._add_quants(quants)

    @api.onchange('barcode_input')
    def _onchange_barcode_input(self):
        code = (self.barcode_input or '').strip()
        if not code:
            return
        self.barcode_input = False
        lot = self.env['stock.lot']
        product = self.env['product.product'].search([('barcode', '=', code)], limit=1)
        if not product:
            lot = self.env['stock.lot'].search(
                [('name', '=', code), ('company_id', 'in', [False, self.company_id.id])], limit=1)
            product = lot.product_id
        if not product:
            return {'warning': {'title': _('Unknown barcode'),
                                'message': _('No product or lot matches "%s".', code)}}
        lines = self.line_ids.filtered(
            lambda l: l.product_id == product and (not lot or l.lot_id == lot))
        if lines:
            line = lines.filtered(lambda l: l.counted)[:1] or lines[:1]
            line.counted_qty += 1
            line.counted = True
        else:
            location = (self.location_ids or self.warehouse_id.lot_stock_id)[:1]
            if product.tracking != 'none' and not lot:
                return {'warning': {'title': _('Scan the lot'),
                                    'message': _('%s is tracked by lot/serial: scan the lot barcode instead.',
                                                 product.display_name)}}
            self.line_ids = [Command.create({
                'product_id': product.id, 'location_id': location.id, 'lot_id': lot.id,
                'theoretical_qty': 0.0, 'counted_qty': 1.0, 'counted': True,
            })]

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_start(self):
        for count in self:
            if not count.line_ids:
                count.action_load_stock()
            if not count.line_ids:
                raise UserError(_('There is no stock to count in the selected locations.'))
            count.line_ids._refresh_theoretical()
            count.state = 'in_progress'

    def action_submit(self):
        for count in self:
            if count.state != 'in_progress':
                continue
            if not count.line_ids.filtered('counted'):
                raise UserError(_('Count at least one line before submitting.'))
            threshold = count.company_id.stock_adv_count_threshold
            needs_approval = count.diff_count and (not threshold or count.abs_diff_value > threshold)
            if needs_approval and not self.env.user.has_group('stock.group_stock_manager'):
                count.state = 'to_approve'
                count.activity_unlink(['mail.mail_activity_data_todo'])
                managers = self.env.ref('stock.group_stock_manager').all_user_ids.filtered(
                    lambda u: count.company_id in u.company_ids)
                for manager in managers[:1]:
                    count.activity_schedule('mail.mail_activity_data_todo', user_id=manager.id,
                                            summary=_('Approve cycle count %s', count.name))
            else:
                count._apply_count()

    def action_approve(self):
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only inventory managers can approve counts.'))
        for count in self.filtered(lambda c: c.state == 'to_approve'):
            count._apply_count()

    def action_reset(self):
        self.filtered(lambda c: c.state in ('to_approve', 'cancel')).write({'state': 'in_progress'})

    def action_cancel(self):
        if any(c.state == 'done' for c in self):
            raise UserError(_('A done count cannot be cancelled.'))
        self.state = 'cancel'
        self.activity_unlink(['mail.mail_activity_data_todo'])

    def _apply_count(self):
        self.ensure_one()
        Quant = self.env['stock.quant'].with_context(inventory_mode=True)
        to_apply = Quant
        for line in self.line_ids.filtered('counted'):
            quant = Quant._gather(line.product_id, line.location_id, lot_id=line.lot_id, strict=True)
            quant = quant.filtered(lambda q: not q.package_id and not q.owner_id)[:1]
            if not quant:
                if line.product_uom_id.compare(line.counted_qty, 0) == 0:
                    continue
                quant = Quant.create({
                    'product_id': line.product_id.id,
                    'location_id': line.location_id.id,
                    'lot_id': line.lot_id.id,
                    'inventory_quantity': line.counted_qty,
                })
            else:
                quant.inventory_quantity = line.counted_qty
            to_apply |= quant
        if to_apply:
            to_apply.sudo().with_context(
                inventory_name=_('Cycle count %s', self.name))._apply_inventory()
            to_apply.sudo().inventory_quantity_set = False
        self.write({'state': 'done', 'approved_by_id': self.env.user.id})
        self.activity_unlink(['mail.mail_activity_data_todo'])

    def action_print(self):
        return self.env.ref('stock_advanced.action_report_stock_adv_count').report_action(self)


class StockAdvCountLine(models.Model):
    _name = 'stock.adv.count.line'
    _description = 'Cycle Count Line'
    _order = 'location_id, product_id, id'

    count_id = fields.Many2one('stock.adv.count', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='count_id.company_id', store=True)
    currency_id = fields.Many2one(related='count_id.currency_id')
    state = fields.Selection(related='count_id.state')
    product_id = fields.Many2one('product.product', required=True, domain="[('is_storable', '=', True)]")
    product_uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    tracking = fields.Selection(related='product_id.tracking')
    location_id = fields.Many2one('stock.location', required=True,
                                  domain="[('usage', '=', 'internal'), ('company_id', '=', company_id)]")
    lot_id = fields.Many2one('stock.lot', 'Lot/Serial', domain="[('product_id', '=', product_id)]")
    theoretical_qty = fields.Float('Theoretical', digits='Product Unit', readonly=True)
    counted_qty = fields.Float('Counted', digits='Product Unit')
    counted = fields.Boolean('Counted?', help='Only counted lines are applied to stock.')
    diff_qty = fields.Float('Difference', compute='_compute_diff', store=True, digits='Product Unit')
    diff_value = fields.Monetary('Value Difference', compute='_compute_diff', store=True)
    note = fields.Char()

    @api.depends('counted', 'counted_qty', 'theoretical_qty', 'product_id')
    def _compute_diff(self):
        for line in self:
            line.diff_qty = line.counted_qty - line.theoretical_qty if line.counted else 0.0
            line.diff_value = line.diff_qty * line.product_id.with_company(line.company_id).standard_price

    @api.onchange('counted_qty')
    def _onchange_counted_qty(self):
        self.counted = True

    def _refresh_theoretical(self):
        Quant = self.env['stock.quant']
        for line in self:
            quants = Quant._gather(line.product_id, line.location_id, lot_id=line.lot_id, strict=True)
            line.theoretical_qty = sum(quants.filtered(lambda q: not q.package_id and not q.owner_id)
                                       .mapped('quantity'))

    def action_set_theoretical(self):
        for line in self:
            line.write({'counted_qty': line.theoretical_qty, 'counted': True})
