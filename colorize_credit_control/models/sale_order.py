from contextvars import ContextVar

from odoo import models, _
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare

_credit_confirmation = ContextVar(
    'colorize_credit_confirmation',
    default=None,
)

class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _get_colorize_credit_data(self):
        self.ensure_one()

        self.check_access_rights('read')
        self.check_access_rule('read')

        company = self.company_id
        currency = company.currency_id

        if company not in self.env.companies:
            raise AccessError(_(
                "No tiene acceso a esta compania."
            ))

        partner = self.partner_id.commercial_partner_id
        partner = partner.sudo().with_company(company)

        credit_limit = partner.credit_limit
        pending_credit = partner.credit

        order_amount = self.currency_id._convert(
            self.amount_total,
            currency,
            company,
            self.date_order.date(),
        )

        total_credit = pending_credit + order_amount

        exceeded_amount = total_credit - credit_limit

        requires_authorization = (
            company.account_use_credit_limit
            and credit_limit > 0
            and float_compare(
                total_credit,
                credit_limit,
                precision_rounding=currency.rounding,
            ) > 0
        )

        return {
            'partner_name': partner.name,
            'currency': currency.name,
            'credit_limit': credit_limit,
            'pending_credit': pending_credit,
            'order_amount': order_amount,
            'total_credit': total_credit,
            'exceeded_amount': exceeded_amount,
            'requires_authorization': requires_authorization,
        }

    def action_confirm(self):
        for order in self:

            order.check_access_rights('write')
            order.check_access_rule('write')

            credit = order._get_colorize_credit_data()

            if credit['requires_authorization'] and _credit_confirmation.get() != (order.env.cr, order.id, order.env.uid):

                raise UserError(_(
                    "COLORIZE - LIMITE DE CREDITO EXCEDIDO\n\n"
                    "Cliente: %s\n"
                    "Credito autorizado: %.2f %s\n"
                    "Saldo pendiente: %.2f\n"
                    "Nuevo pedido: %.2f\n"
                    "Total comprometido: %.2f\n"
                    "Credito excedido: %.2f\n\n"
                    "Solicite autorizacion al encargado de creditos."
                ) % (
                    credit['partner_name'],
                    credit['credit_limit'],
                    credit['currency'],
                    credit['pending_credit'],
                    credit['order_amount'],
                    credit['total_credit'],
                    credit['exceeded_amount'],
                ))

        return super().action_confirm()

    def action_generate_credit_code(self):
        self.ensure_one()

        authorization_id, code = self.env[
            'colorize.credit.authorization'
        ]._generate_authorization(self)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Autorizacion de credito Colorize'),
                'message': _(
                    "Pedido: %s\n"
                    "Codigo: %s\n"
                    "Vigencia: 30 minutos."
                ) % (self.name, code),
                'type': 'success',
                'sticky': True,
            },
        }


    def action_colorize_confirm(self):
        self.ensure_one()

        self.check_access_rights('write')
        self.check_access_rule('write')

        if self.state not in ('draft', 'sent'):
            raise UserError(_(
                "El pedido ya no esta pendiente."
            ))

        credit = self._get_colorize_credit_data()

        if not credit['requires_authorization']:
            return self.action_confirm()

        return {
            'type': 'ir.actions.act_window',
            'name': _('Autorizacion de credito Colorize'),
            'res_model': 'colorize.credit.authorization.wizard',
            'view_mode': 'form',
            'views': [(
                self.env.ref(
                    'colorize_credit_control.view_colorize_credit_authorization_wizard_form'
                ).id,
                'form',
            )],
            'target': 'new',
            'context': {
                'default_order_id': self.id,
            },
        }


    def _action_confirm_with_credit_code(self, code):
        self.ensure_one()

        self.check_access_rights('write')
        self.check_access_rule('write')

        self.flush_recordset()

        self.env.cr.execute(
            """
            SELECT id
            FROM sale_order
            WHERE id = %s
            FOR UPDATE
            """,
            (self.id,),
        )

        self.invalidate_recordset()
        self.check_access_rule('write')

        valid, message = self.env[
            'colorize.credit.authorization'
        ]._validate_authorization(self, code)

        if not valid:
            return False, message

        token = _credit_confirmation.set(
            (self.env.cr, self.id, self.env.uid)
        )

        try:
            self.action_confirm()

            if self.state != 'sale':
                raise UserError(_(
                    "El pedido no pudo confirmarse. "
                    "Revise las demas autorizaciones pendientes."
                ))
        finally:
            _credit_confirmation.reset(token)

        return True, _("Pedido autorizado y confirmado.")
