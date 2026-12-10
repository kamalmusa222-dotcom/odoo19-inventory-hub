from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class StockAdvRequest(models.Model):
    _name = 'stock.adv.request'
    _description = 'Internal Stock Request'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'priority desc, date_required, id desc'

    name = fields.Char(default=lambda self: _('New'), readonly=True, copy=False)
    requested_by_id = fields.Many2one('res.users', 'Requested By', required=True, tracking=True,
                                      default=lambda self: self.env.user, domain="[('share', '=', False)]")
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    warehouse_id = fields.Many2one('stock.warehouse', 'Source Warehouse', required=True, check_company=True,
                                   default=lambda self: self.env['stock.warehouse'].search(
                                       [('company_id', '=', self.env.company.id)], limit=1))
    location_id = fields.Many2one('stock.location', 'Source Location', check_company=True,
                                  domain="[('usage', '=', 'internal'), ('warehouse_id', '=', warehouse_id)]",
                                  help='Defaults to the warehouse stock location.')
    location_dest_id = fields.Many2one('stock.location', 'Deliver To', required=True, check_company=True,
                                       domain="[('usage', 'in', ('internal', 'transit'))]", tracking=True)
    date_required = fields.Date('Required By', default=fields.Date.context_today, required=True, tracking=True)
    priority = fields.Selection([('0', 'Normal'), ('1', 'Urgent')], default='0')
    reason = fields.Text('Purpose')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Waiting Approval'),
        ('approved', 'In Transfer'),
        ('done', 'Delivered'),
        ('rejected', 'Rejected'),
        ('cancel', 'Cancelled'),
    ], default='draft', tracking=True, copy=False, index=True)
    approved_by_id = fields.Many2one('res.users', 'Approved By', readonly=True, copy=False, tracking=True)
    approved_date = fields.Datetime(readonly=True, copy=False)
    rejection_reason = fields.Text(readonly=True, copy=False)
    line_ids = fields.One2many('stock.adv.request.line', 'request_id', string='Products', copy=True)
    picking_ids = fields.One2many('stock.picking', 'stock_adv_request_id', string='Transfers', copy=False,
                                  groups='stock.group_stock_user')
    picking_count = fields.Integer(compute='_compute_picking_count', compute_sudo=True)

    @api.depends('picking_ids')
    def _compute_picking_count(self):
        for request in self:
            request.picking_count = len(request.picking_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('stock.adv.request') or _('New')
        return super().create(vals_list)

    def unlink(self):
        if any(r.state not in ('draft', 'cancel', 'rejected') for r in self):
            raise UserError(_('Only draft, rejected or cancelled requests can be deleted.'))
        return super().unlink()

    # ------------------------------------------------------------------
    def action_submit(self):
        for request in self:
            if not request.line_ids:
                raise UserError(_('Add at least one product to request %s.', request.name))
            request.state = 'submitted'
            managers = self.env.ref('stock.group_stock_manager').all_user_ids.filtered(
                lambda u: request.company_id in u.company_ids and not u.share)
            if managers:
                request.activity_schedule('mail.mail_activity_data_todo', user_id=managers[0].id,
                                          summary=_('Approve stock request %s', request.name))

    def _check_manager(self):
        if not self.env.user.has_group('stock.group_stock_manager'):
            raise UserError(_('Only inventory managers can approve or reject stock requests.'))

    def action_approve(self):
        self._check_manager()
        for request in self.filtered(lambda r: r.state == 'submitted'):
            request.write({'state': 'approved', 'approved_by_id': self.env.user.id,
                           'approved_date': fields.Datetime.now()})
            request.sudo()._create_picking()
            request.activity_unlink(['mail.mail_activity_data_todo'])
            request.message_post(body=_('Request approved; transfer %s created.',
                                        request.sudo().picking_ids[-1:].name),
                                 partner_ids=request.requested_by_id.partner_id.ids)

    def action_open_reject(self):
        self._check_manager()
        return {
            'name': _('Reject Request'),
            'type': 'ir.actions.act_window',
            'res_model': 'stock.adv.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_ids': self.ids},
        }

    def _do_reject(self, reason):
        self._check_manager()
        for request in self:
            request.write({'state': 'rejected', 'rejection_reason': reason})
            request.activity_unlink(['mail.mail_activity_data_todo'])
            request.message_post(body=_('Request rejected: %s', reason),
                                 partner_ids=request.requested_by_id.partner_id.ids)

    def action_cancel(self):
        for request in self:
            if request.state == 'done':
                raise UserError(_('A delivered request cannot be cancelled.'))
            if request.state == 'approved' and not self.env.user.has_group('stock.group_stock_user'):
                raise UserError(_('The transfer is already in progress: ask the warehouse to cancel it.'))
            request.sudo().picking_ids.filtered(lambda p: p.state not in ('done', 'cancel')).action_cancel()
            request.state = 'cancel'
            request.activity_unlink(['mail.mail_activity_data_todo'])

    def action_draft(self):
        self.filtered(lambda r: r.state in ('rejected', 'cancel')).write({'state': 'draft'})

    def _create_picking(self):
        self.ensure_one()
        picking_type = self.warehouse_id.int_type_id
        if not picking_type:
            raise UserError(_('Warehouse %s has no internal transfer operation type.', self.warehouse_id.name))
        source = self.location_id or self.warehouse_id.lot_stock_id
        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'location_id': source.id,
            'location_dest_id': self.location_dest_id.id,
            'origin': self.name,
            'scheduled_date': fields.Datetime.to_datetime(self.date_required),
            'stock_adv_request_id': self.id,
            'company_id': self.company_id.id,
            'move_ids': [Command.create({
                'product_id': line.product_id.id,
                'product_uom_qty': line.qty,
                'product_uom': line.product_uom_id.id,
                'location_id': source.id,
                'location_dest_id': self.location_dest_id.id,
                'company_id': self.company_id.id,
            }) for line in self.line_ids],
        })
        picking.action_confirm()
        picking.action_assign()
        return picking

    def _check_done(self):
        for request in self.filtered(lambda r: r.state == 'approved'):
            pickings = request.picking_ids.filtered(lambda p: p.state != 'cancel')
            if pickings and all(p.state == 'done' for p in pickings):
                request.state = 'done'
                request.message_post(body=_('All products were delivered.'),
                                     partner_ids=request.requested_by_id.partner_id.ids)

    def action_view_pickings(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('stock.action_picking_tree_all')
        action['domain'] = [('id', 'in', self.picking_ids.ids)]
        action['context'] = {'create': False}
        if len(self.picking_ids) == 1:
            action.update(views=[(False, 'form')], res_id=self.picking_ids.id)
        return action


class StockAdvRequestLine(models.Model):
    _name = 'stock.adv.request.line'
    _description = 'Internal Stock Request Line'

    request_id = fields.Many2one('stock.adv.request', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='request_id.company_id', store=True)
    product_id = fields.Many2one('product.product', required=True, check_company=True,
                                 domain="[('type', '=', 'consu')]")
    product_uom_id = fields.Many2one('uom.uom', 'Unit', compute='_compute_product_uom_id', store=True,
                                     readonly=False, required=True, precompute=True)
    qty = fields.Float('Quantity', digits='Product Unit', default=1.0, required=True)
    qty_available = fields.Float('Available', compute='_compute_qty_available', digits='Product Unit')
    qty_done = fields.Float('Delivered', compute='_compute_qty_done', digits='Product Unit', compute_sudo=True)
    note = fields.Char()

    _qty_positive = models.Constraint('CHECK(qty > 0)', 'Requested quantities must be positive.')

    @api.depends('product_id')
    def _compute_product_uom_id(self):
        for line in self:
            line.product_uom_id = line.product_id.uom_id

    @api.depends('product_id', 'request_id.warehouse_id', 'request_id.location_id')
    def _compute_qty_available(self):
        for line in self:
            request = line.request_id
            ctx = {'location': request.location_id.id} if request.location_id else \
                {'warehouse_id': request.warehouse_id.id}
            line.qty_available = line.product_id.with_context(**ctx).sudo().free_qty if line.product_id else 0.0

    @api.depends('request_id.picking_ids.move_ids.quantity', 'request_id.picking_ids.state')
    def _compute_qty_done(self):
        for line in self:
            moves = line.request_id.picking_ids.move_ids.filtered(
                lambda m: m.state == 'done' and m.product_id == line.product_id)
            line.qty_done = sum(m.product_uom._compute_quantity(m.quantity, line.product_uom_id) for m in moves)
