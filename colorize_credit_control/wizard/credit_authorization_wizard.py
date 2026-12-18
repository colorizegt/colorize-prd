from odoo import api, fields, models, _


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
    )

    partner_id = fields.Many2one(
        'res.partner',
        related='order_id.partner_id',
        string='Cliente',
        readonly=True,
    )

    currency_id = fields.Many2one(
        'res.currency',
        related='company_id.currency_id',
        readonly=True,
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

    @api.depends('order_id')
    def _compute_credit_data(self):
        for wizard in self:
            credit = {}

            if wizard.order_id:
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

        valid, message = (
            self.order_id._action_confirm_with_credit_code(
                self.authorization_code
            )
        )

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
