from datetime import timedelta

from odoo import _, api, fields, models

from .stock_adv_aging_report import AGE_BUCKETS


class StockAdvDashboard(models.AbstractModel):
    _name = 'stock.adv.dashboard'
    _description = 'Advanced Inventory Dashboard'

    @api.model
    def _menu_sections(self, is_user, is_manager, badges):
        """Navigation tiles of the hub, filtered by the user's rights."""
        sections = [
            {
                'title': _('Requests'), 'icon': 'fa-shopping-basket', 'items': [
                    {'label': _('My Requests'), 'icon': 'fa-user', 'action': 'stock_advanced.action_stock_adv_request_my',
                     'color': 'blue', 'show': True, 'hint': _('Ask the warehouse for products')},
                    {'label': _('To Approve'), 'icon': 'fa-check-square-o',
                     'action': 'stock_advanced.action_stock_adv_request_to_approve', 'color': 'amber',
                     'show': is_manager, 'badge': badges.get('requests_pending'),
                     'hint': _('Requests waiting for your decision')},
                    {'label': _('All Requests'), 'icon': 'fa-list-ul', 'action': 'stock_advanced.action_stock_adv_request',
                     'color': 'slate', 'show': is_user, 'hint': _('Every internal request')},
                ],
            },
            {
                'title': _('Planning'), 'icon': 'fa-line-chart', 'items': [
                    {'label': _('Demand Forecast'), 'icon': 'fa-area-chart',
                     'action': 'stock_advanced.action_stock_adv_forecast', 'color': 'violet', 'show': is_user,
                     'badge': badges.get('to_reorder'), 'hint': _('Days of cover and reorder suggestions')},
                    {'label': _('Recompute Forecast'), 'icon': 'fa-refresh',
                     'action': 'stock_advanced.action_stock_adv_forecast_wizard', 'color': 'violet',
                     'show': is_user, 'hint': _('Rebuild suggestions now')},
                    {'label': _('ABC / XYZ Analysis'), 'icon': 'fa-sort-amount-desc',
                     'action': 'stock_advanced.action_stock_adv_product_abc', 'color': 'teal', 'show': is_user,
                     'hint': _('Products by value and demand stability')},
                    {'label': _('Run Classification'), 'icon': 'fa-magic',
                     'action': 'stock_advanced.action_stock_adv_classify_wizard', 'color': 'teal',
                     'show': is_manager, 'hint': _('Reclassify all products')},
                    {'label': _('Replenishment'), 'icon': 'fa-truck', 'action': 'stock.action_orderpoint',
                     'color': 'green', 'show': is_user, 'hint': _('Standard reordering rules')},
                ],
            },
            {
                'title': _('Counting'), 'icon': 'fa-barcode', 'items': [
                    {'label': _('Count Sessions'), 'icon': 'fa-barcode', 'action': 'stock_advanced.action_stock_adv_count',
                     'color': 'blue', 'show': is_user, 'badge': badges.get('counts_open'),
                     'hint': _('Scan and count stock')},
                    {'label': _('Cycle Count Plans'), 'icon': 'fa-calendar',
                     'action': 'stock_advanced.action_stock_adv_cycle_plan', 'color': 'indigo',
                     'show': is_user, 'badge': badges.get('plans_due'), 'hint': _('Recurring count schedules')},
                    {'label': _('Physical Inventory'), 'icon': 'fa-cubes', 'action': 'stock.action_view_inventory_tree',
                     'color': 'slate', 'show': is_user, 'hint': _('Standard inventory adjustments')},
                ],
            },
            {
                'title': _('Analysis'), 'icon': 'fa-pie-chart', 'items': [
                    {'label': _('Stock Aging'), 'icon': 'fa-hourglass-half',
                     'action': 'stock_advanced.action_stock_adv_aging_report', 'color': 'amber', 'show': is_user,
                     'hint': _('How long stock has been sitting')},
                    {'label': _('Dead Stock'), 'icon': 'fa-archive',
                     'action': 'stock_advanced.action_stock_adv_dead_stock', 'color': 'red', 'show': is_user,
                     'badge': badges.get('dead_lines'), 'hint': _('Stock with no movement')},
                    {'label': _('Moves Analysis'), 'icon': 'fa-exchange', 'action': 'stock.stock_move_action',
                     'color': 'slate', 'show': is_manager, 'hint': _('Every stock movement')},
                    {'label': _('Settings'), 'icon': 'fa-cog', 'action': 'stock.action_stock_config_settings',
                     'color': 'slate', 'show': is_manager, 'hint': _('Lead time, safety, thresholds')},
                ],
            },
        ]
        result = []
        for section in sections:
            items = [i for i in section['items'] if i.pop('show')]
            if items:
                result.append(dict(section, items=items))
        return result

    @api.model
    def get_dashboard_data(self):
        user = self.env.user
        company = self.env.company
        is_user = user.has_group('stock.group_stock_user')
        is_manager = user.has_group('stock.group_stock_manager')
        today = fields.Date.context_today(self)
        Request = self.env['stock.adv.request']
        my_requests = Request.search([('requested_by_id', '=', user.id)], limit=5, order='id desc')
        data = {
            'is_user': is_user,
            'is_manager': is_manager,
            'currency_id': company.currency_id.id,
            'company': company.name,
            'user': user.name,
            'kpis': {},
            'my_requests': [{
                'id': r.id, 'name': r.name, 'state': r.state,
                'state_label': dict(r._fields['state']._description_selection(self.env))[r.state],
                'date': fields.Date.to_string(r.date_required), 'lines': len(r.line_ids),
            } for r in my_requests],
        }
        badges = {}
        if is_user:
            dom = [('company_id', '=', company.id)]
            quants = self.env['stock.quant']._read_group(
                dom + [('location_id.usage', '=', 'internal'), ('quantity', '>', 0)],
                ['product_id'], ['quantity:sum'])
            stock_value = sum(p.with_company(company).standard_price * qty for p, qty in quants)
            Forecast = self.env['stock.adv.forecast']
            fstates = dict(Forecast._read_group(dom, ['state'], ['__count']))
            suggested = Forecast._read_group(dom + [('suggested_qty', '>', 0)], [], ['suggested_value:sum'])[0][0]
            Aging = self.env['stock.adv.aging.report']
            aging = dict(Aging._read_group(dom, ['age_bucket'], ['stock_value:sum']))
            dead = Aging._read_group(dom + [('is_dead', '=', True)], [], ['stock_value:sum', '__count'])[0]
            Count = self.env['stock.adv.count']
            accuracy = Count._read_group(
                dom + [('state', '=', 'done'), ('date', '>=', today - timedelta(days=90))], [], ['accuracy:avg'])[0][0]
            Picking = self.env['stock.picking']
            late = Picking.search_count(dom + [('state', 'in', ('confirmed', 'waiting', 'assigned')),
                                               ('scheduled_date', '<', fields.Datetime.now())])
            ready = Picking.search_count(dom + [('state', '=', 'assigned')])
            products = self.env['product.product'].with_company(company)
            abc = []
            for code, label in [('a', 'A'), ('b', 'B'), ('c', 'C')]:
                group = products.search([('stock_adv_abc', '=', code), ('is_storable', '=', True)])
                abc.append({'code': code, 'label': label, 'count': len(group),
                            'value': sum(group.mapped('stock_adv_usage_value'))})
            critical_rows = Forecast.search(dom + [('state', 'in', ('out', 'critical', 'reorder'))], limit=6)
            badges = {
                'requests_pending': Request.search_count(dom + [('state', '=', 'submitted')]),
                'to_reorder': sum(fstates.get(s, 0) for s in ('out', 'critical', 'reorder')),
                'counts_open': Count.search_count(dom + [('state', 'in', ('in_progress', 'to_approve'))]),
                'plans_due': self.env['stock.adv.cycle.plan'].search_count(dom + [('next_date', '<=', today)]),
                'dead_lines': dead[1],
            }
            data['kpis'] = {
                'stock_value': stock_value,
                'sku_count': len(quants),
                'out': fstates.get('out', 0),
                'critical': fstates.get('critical', 0),
                'reorder': fstates.get('reorder', 0),
                'overstock': fstates.get('overstock', 0),
                'suggested_value': suggested or 0.0,
                'requests_pending': badges['requests_pending'],
                'requests_transfer': Request.search_count(dom + [('state', '=', 'approved')]),
                'counts_open': badges['counts_open'],
                'counts_to_approve': Count.search_count(dom + [('state', '=', 'to_approve')]),
                'plans_due': badges['plans_due'],
                'accuracy': round(accuracy or 0.0, 1),
                'has_accuracy': accuracy is not None,
                'dead_value': dead[0] or 0.0,
                'dead_lines': dead[1],
                'late_pickings': late,
                'ready_pickings': ready,
                'forecast_date': fields.Datetime.to_string(
                    Forecast.search(dom, limit=1, order='computed_on desc').computed_on) or False,
            }
            data['aging'] = [{'code': code, 'label': label, 'value': aging.get(code, 0.0)}
                             for code, label in AGE_BUCKETS]
            data['abc'] = abc
            state_labels = dict(Forecast._fields['state']._description_selection(self.env))
            data['critical'] = [{
                'id': r.id, 'state_label': state_labels.get(r.state), 'product': r.product_id.display_name, 'warehouse': r.warehouse_id.code,
                'state': r.state, 'cover': r.days_of_cover, 'suggested': r.suggested_qty,
                'uom': r.uom_id.name,
            } for r in critical_rows]
        data['sections'] = self._menu_sections(is_user, is_manager, badges)
        return data
