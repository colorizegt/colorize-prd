
# -*- coding: utf-8 -*-

from contextvars import ContextVar

from odoo import models, api, _
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare


_credit_confirmation = ContextVar(
    'colorize_credit_confirmation',
    default=None,
)

_credit_standard_confirmation = ContextVar(
    'colorize_credit_standard_confirmation',
    default=None,
)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    @api.model_create_multi
    def create(self, vals_list):

        for vals in vals_list:
            state = vals.get('state')

            if 'state' not in vals:
                state = self.default_get(['state']).get('state')

            if state == 'sale':
                raise AccessError(_(
                    "No puede crear directamente un pedido confirmado. "
                    "Debe utilizar el proceso de confirmacion."
                ))

        return super().create(vals_list)

    def write(self, vals):

        if vals.get('state') == 'sale':

            self.check_access_rights('write')
            self.check_access_rule('write')

            orders = self.filtered(
                lambda order: order.state != 'sale'
            )

            if orders:

                authorization = _credit_standard_confirmation.get()

                if (
                    not authorization
                    or authorization[0] is not self.env.cr
                    or authorization[1] != self.env.uid
                    or not set(orders.ids).issubset(
                        authorization[2]
                    )
                ):
                    raise AccessError(_(
                        "No puede confirmar directamente el pedido. "
                        "Debe utilizar el proceso de autorizacion."
                    ))

        return super().write(vals)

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
            and company.sudo().colorize_credit_control_enabled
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

    def _colorize_prepare_discount(self):
        self.ensure_one()

        prepare_discount = getattr(
            self,
            '_discount_prepare_confirmation',
            None,
        )

        if prepare_discount:
            return prepare_discount()

        return False

    def action_confirm(self):

        self.check_access_rights('write')
        self.check_access_rule('write')

        for order in self:

            if order.state not in ('draft', 'sent'):
                raise UserError(_(
                    "El pedido no se encuentra en un estado "
                    "valido para su confirmacion."
                ))

        # Primero verificar el control de descuentos.

        if len(self) == 1:

            if self._colorize_prepare_discount():
                return True

        elif len(self) > 1:

            for order in self:

                requires_discount = getattr(
                    order,
                    '_discount_requires_approval',
                    None,
                )

                if requires_discount and requires_discount():
                    raise UserError(_(
                        "Uno o varios pedidos requieren autorizacion "
                        "de descuento. Confirme los pedidos "
                        "individualmente."
                    ))

        # Despues verificar el limite de credito.

        for order in self:

            credit = order._get_colorize_credit_data()

            if (
                credit['requires_authorization']
                and _credit_confirmation.get() != (
                    order.env.cr,
                    order.id,
                    order.env.uid,
                )
            ):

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

        token = _credit_standard_confirmation.set((
            self.env.cr,
            self.env.uid,
            frozenset(self.ids),
        ))

        try:
            return super().action_confirm()

        finally:
            _credit_standard_confirmation.reset(token)

    def action_generate_credit_code(self):
        self.ensure_one()

        self.check_access_rights('read')
        self.check_access_rule('read')

        if self.state not in ('draft', 'sent'):
            raise UserError(_(
                "El pedido debe estar en cotizacion "
                "para generar una autorizacion de credito."
            ))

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

        # Solicitar primero la autorizacion de descuento.

        if self._colorize_prepare_discount():
            return True

        # Verificar el credito despues del descuento.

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

        if self.state == 'waiting for approval':
            return False, _(
                "El pedido tiene una autorizacion de descuento "
                "pendiente. Cierre esta ventana y revise el pedido."
            )

        if self.state not in ('draft', 'sent'):
            return False, _(
                "El pedido ya no esta disponible "
                "para su confirmacion."
            )

        # Revisar nuevamente el descuento antes de consumir
        # el codigo de autorizacion de credito.

        if self._colorize_prepare_discount():
            return False, _(
                "El pedido requiere una nueva autorizacion "
                "de descuento. Cierre esta ventana "
                "y revise la solicitud."
            )

        valid, message = self.env[
            'colorize.credit.authorization'
        ]._validate_authorization(self, code)

        if not valid:
            return False, message

        token = _credit_confirmation.set((
            self.env.cr,
            self.id,
            self.env.uid,
        ))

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
