
# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


class CreditAuthorizationWizard(models.TransientModel):
    _name = 'colorize.credit.authorization.wizard'
    _description = 'Ventana de autorizacion de credito Colorize'
    _check_company_auto = True

    order_id = fields.Many2one(
        'sale.order',
        string='Pedido de venta',
        required=True,
        readonly=True,
        check_company=True,
    )

    company_id = fields.Many2one(
        'res.company',
        related='order_id.company_id',
        readonly=True,
        compute_sudo=False,
    )

    partner_id = fields.Many2one(
        'res.partner',
        related='order_id.partner_id',
        string='Cliente',
        readonly=True,
        compute_sudo=False,
    )

    currency_id = fields.Many2one(
        'res.currency',
        related='company_id.currency_id',
        readonly=True,
        compute_sudo=False,
    )

    credit_limit = fields.Monetary(
        string='Limite de credito',
        compute='_compute_credit_data',
    )

    pending_credit = fields.Monetary(
        string='Saldo pendiente',
        compute='_compute_credit_data',
    )

    order_amount = fields.Monetary(
        string='Importe del pedido',
        compute='_compute_credit_data',
    )

    total_credit = fields.Monetary(
        string='Total comprometido',
        compute='_compute_credit_data',
    )

    exceeded_amount = fields.Monetary(
        string='Credito excedido',
        compute='_compute_credit_data',
    )

    authorization_code = fields.Char(
        string='Codigo de autorizacion',
        copy=False,
    )

    error_message = fields.Char(
        string='Mensaje de validacion',
        readonly=True,
    )

    def _check_credit_order(self, order):

        if not order or not order.exists():
            raise UserError(_(
                "El pedido de venta no esta disponible."
            ))

        order.ensure_one()

        order.check_access_rights('read')
        order.check_access_rule('read')

        order.check_access_rights('write')
        order.check_access_rule('write')

        if order.company_id not in self.env.companies:
            raise AccessError(_(
                "No tiene acceso a esta compania."
            ))

    @api.model_create_multi
    def create(self, vals_list):

        wizards = super().create(vals_list)

        for wizard in wizards:

            wizard._check_credit_order(
                wizard.order_id
            )

        return wizards

    def write(self, vals):

        self.check_access_rights('write')
        self.check_access_rule('write')

        if 'order_id' in vals:

            for wizard in self:

                if vals['order_id'] != wizard.order_id.id:

                    raise AccessError(_(
                        "No puede cambiar el pedido asociado "
                        "a esta solicitud de autorizacion."
                    ))

        return super().write(vals)

    @api.depends(
        'order_id',
        'order_id.amount_total',
        'order_id.partner_id',
        'order_id.company_id',
        'order_id.currency_id',
        'order_id.date_order',
    )
    def _compute_credit_data(self):

        for wizard in self:

            credit = {}

            if wizard.order_id:

                wizard._check_credit_order(
                    wizard.order_id
                )

                credit = (
                    wizard.order_id._get_colorize_credit_data()
                )

            wizard.credit_limit = credit.get(
                'credit_limit', 0.0
            )

            wizard.pending_credit = credit.get(
                'pending_credit', 0.0
            )

            wizard.order_amount = credit.get(
                'order_amount', 0.0
            )

            wizard.total_credit = credit.get(
                'total_credit', 0.0
            )

            wizard.exceeded_amount = max(
                credit.get('exceeded_amount', 0.0),
                0.0,
            )

    def action_authorize(self):

        self.ensure_one()

        self.check_access_rights('write')
        self.check_access_rule('write')

        self._check_credit_order(
            self.order_id
        )

        code = self.authorization_code

        try:

            with self.env.cr.savepoint():

                valid, message = (
                    self.order_id._action_confirm_with_credit_code(
                        code
                    )
                )

        except UserError as error:

            valid = False
            message = str(error)

        self.write({
            'authorization_code': False,
            'error_message': False if valid else message,
        })

        if valid:

            return {
                'type': 'ir.actions.act_window_close',
            }

        return {
            'type': 'ir.actions.act_window',
            'name': _('Autorizacion de credito Colorize'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
