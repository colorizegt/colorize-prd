
# -*- coding: utf-8 -*-

import hashlib
import json
from contextvars import ContextVar

from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError


_discount_confirmation = ContextVar(
    'discount_confirmation',
    default=None,
)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    state = fields.Selection(
        selection_add=[
            ('waiting for approval', 'Waiting For Approval'),
        ],
        ondelete={
            'waiting for approval': 'set default',
        },
    )

    email_id = fields.Many2one(
        'res.users',
        string='Request to Approve',
        copy=False,
    )

    discount_approved = fields.Many2one(
        'res.users',
        string='Discount Approved By',
        readonly=True,
        copy=False,
    )

    discount_approved_at = fields.Datetime(
        readonly=True,
        copy=False,
    )

    discount_approval_fingerprint = fields.Char(
        readonly=True,
        copy=False,
    )

    discount_request_fingerprint = fields.Char(
        readonly=True,
        copy=False,
    )

    discount_request_user_id = fields.Many2one(
        'res.users',
        readonly=True,
        copy=False,
    )

    discount_previous_state = fields.Char(
        readonly=True,
        copy=False,
    )

    def _discount_protected_fields(self):
        return {
            'discount_approved',
            'discount_approved_at',
            'discount_approval_fingerprint',
            'discount_request_fingerprint',
            'discount_request_user_id',
            'discount_previous_state',
        }

    @api.model_create_multi
    def create(self, vals_list):
        protected = self._discount_protected_fields()
        default_state = self.default_get(['state']).get(
            'state', 'draft'
        )

        for vals in vals_list:
            if vals.get('state', default_state) in (
                'sale', 'waiting for approval'
            ):
                raise UserError(_(
                    "El pedido debe crearse como cotizacion."
                ))

            for name in protected:
                if vals.get(name):
                    raise AccessError(_(
                        "No puede asignar una autorizacion directamente."
                    ))
                vals[name] = False

        return super().create(vals_list)

    def write(self, vals):
        if self._discount_protected_fields().intersection(vals):
            raise AccessError(_(
                "No puede modificar los datos de autorizacion directamente."
            ))

        if vals.get('state') == 'waiting for approval':
            raise AccessError(_(
                "Utilice el proceso de solicitud de autorizacion."
            ))

        if vals.get('state') == 'sale':
            confirmation = _discount_confirmation.get()

            for order in self:
                if order.state != 'sale':
                    if (
                        not confirmation
                        or confirmation[0] != self.env.cr
                        or confirmation[1] != self.env.uid
                        or order.id not in confirmation[2]
                    ):
                        raise AccessError(_(
                            "Utilice el proceso normal de confirmacion."
                        ))

        if vals.get('state') in ('draft', 'sent'):
            if any(
                order.state == 'waiting for approval'
                for order in self
            ):
                raise UserError(_(
                    "Primero debe resolver la solicitud de descuento."
                ))

        if vals.get('state') in ('draft', 'sent', 'cancel'):
            vals = dict(vals)
            vals.update({
                name: False
                for name in self._discount_protected_fields()
            })

        return super().write(vals)

    def _discount_fingerprint(self):
        self.ensure_one()

        data = {
            'company': self.company_id.id,
            'partner': self.partner_id.id,
            'invoice_partner': self.partner_invoice_id.id,
            'shipping_partner': self.partner_shipping_id.id,
            'currency': self.currency_id.id,
            'pricelist': self.pricelist_id.id,
            'payment_term': self.payment_term_id.id,
            'salesperson': self.user_id.id,
            'approver': self.email_id.id,
            'total': self.amount_total,
            'lines': [
                {
                    'id': line.id,
                    'product': line.product_id.id,
                    'quantity': line.product_uom_qty,
                    'uom': line.product_uom.id,
                    'price': line.price_unit,
                    'discount': line.discount,
                    'taxes': sorted(line.tax_id.ids),
                }
                for line in self.order_line.sorted('id')
                if not line.display_type
            ],
        }

        payload = json.dumps(
            data,
            sort_keys=True,
            separators=(',', ':'),
        ).encode('utf-8')

        return hashlib.sha256(payload).hexdigest()

    def _discount_requires_approval(self):
        self.ensure_one()

        if not self.company_id.sudo().colorize_discount_control_enabled:
            return False

        if (
            self.discount_approved
            and self.discount_approval_fingerprint
            == self._discount_fingerprint()
        ):
            return False

        limit = self.env.user.sudo().allow_discount

        if self.user_id:
            limit = min(
                limit,
                self.user_id.sudo().allow_discount,
            )

        return any(
            line.discount > limit
            for line in self.order_line
            if not line.display_type
        )

    def _discount_prepare_confirmation(self):
        self.ensure_one()

        self.check_access_rights('write')
        self.check_access_rule('write')

        if self.state not in ('draft', 'sent'):
            raise UserError(_(
                "El pedido no esta pendiente de confirmacion."
            ))

        if not self._discount_requires_approval():
            return False

        approver = self.email_id.sudo()

        if not approver or not approver.active:
            raise UserError(_(
                "Seleccione un encargado de autorizar descuentos."
            ))

        if self.company_id not in approver.company_ids:
            raise AccessError(_(
                "El encargado no pertenece a esta compania."
            ))

        approver_order = self.with_user(
            approver.id
        ).with_context(
            allowed_company_ids=[self.company_id.id]
        )

        if not approver_order.env.user.has_group(
            'sale_order_discount_approval_app.discount_approval_manager'
        ):
            raise AccessError(_(
                "El usuario seleccionado no puede autorizar descuentos."
            ))

        if approver.id in (
            self.env.uid, self.user_id.id
        ):
            raise UserError(_(
                "La autorizacion debe realizarla otro colaborador."
            ))

        if not approver.email:
            raise UserError(_(
                "El encargado debe tener un correo electronico."
            ))

        approver_order.check_access_rights('write')
        approver_order.check_access_rule('write')

        super(SaleOrder, self).write({
            'discount_approved': False,
            'discount_approved_at': False,
            'discount_approval_fingerprint': False,
            'discount_request_fingerprint':
                self._discount_fingerprint(),
            'discount_request_user_id': self.env.uid,
            'discount_previous_state': self.state,
            'state': 'waiting for approval',
        })

        template = self.env.ref(
            'sale_order_discount_approval_app.discount_email_template_ids'
        )

        template.send_mail(
            self.id,
            force_send=False,
        )

        return True

    def action_confirm(self):
        for order in self:
            order.check_access_rights('write')
            order.check_access_rule('write')

            if order.state not in ('draft', 'sent'):
                raise UserError(_(
                    "El pedido no esta pendiente de confirmacion."
                ))

        if len(self) > 1:
            if any(
                order._discount_requires_approval()
                for order in self
            ):
                raise UserError(_(
                    "Confirme individualmente los pedidos "
                    "que requieren autorizacion de descuento."
                ))

        elif self:
            if self._discount_prepare_confirmation():
                return True

        token = _discount_confirmation.set((
            self.env.cr,
            self.env.uid,
            frozenset(self.ids),
        ))

        try:
            return super().action_confirm()
        finally:
            _discount_confirmation.reset(token)

    def button_approve(self):
        self.ensure_one()

        self.check_access_rights('write')
        self.check_access_rule('write')

        if not self.env.user.has_group(
            'sale_order_discount_approval_app.discount_approval_manager'
        ):
            raise AccessError(_(
                "No tiene permiso para autorizar descuentos."
            ))

        if self.state != 'waiting for approval':
            raise UserError(_(
                "El pedido no tiene una autorizacion pendiente."
            ))

        if not self.discount_request_fingerprint:
            raise UserError(_(
                "Solicitud anterior al nuevo control. "
                "Debe revisarse antes de continuar."
            ))

        if self.email_id.id != self.env.uid:
            raise AccessError(_(
                "La solicitud fue asignada a otro encargado."
            ))

        if self.env.uid in (
            self.discount_request_user_id.id,
            self.user_id.id,
        ):
            raise AccessError(_(
                "No puede autorizar su propio descuento."
            ))

        fingerprint = self._discount_fingerprint()

        if fingerprint != self.discount_request_fingerprint:
            raise UserError(_(
                "El pedido fue modificado. "
                "Debe solicitar una nueva autorizacion."
            ))

        previous_state = self.discount_previous_state

        if previous_state not in ('draft', 'sent'):
            previous_state = 'draft'

        super(SaleOrder, self).write({
            'discount_approved': self.env.uid,
            'discount_approved_at': fields.Datetime.now(),
            'discount_approval_fingerprint': fingerprint,
            'discount_request_fingerprint': False,
            'discount_previous_state': False,
            'state': previous_state,
        })

        # COLORIZE: Registro de autorizacion en el historial.

        max_discount = max(
            (
                line.discount
                for line in self.order_line
                if not line.display_type
            ),
            default=0.0,
        )

        self.message_post(
            body=(
                "DESCUENTO AUTORIZADO | COLORIZE. "
                "Autorizado por: %s. "
                "Descuento máximo aprobado por línea: %.2f%%."
            ) % (
                self.env.user.name,
                max_discount,
            ),
            message_type='comment',
            subtype_xmlid='mail.mt_note',
        )

        return True

    def action_discount_reset(self):
        self.ensure_one()

        self.check_access_rights('write')
        self.check_access_rule('write')

        if (
            self.state != 'waiting for approval'
            or not self.discount_request_fingerprint
        ):
            raise UserError(_(
                "No existe una solicitud nueva para restablecer."
            ))

        previous_state = self.discount_previous_state

        if previous_state not in ('draft', 'sent'):
            previous_state = 'draft'

        values = {
            name: False
            for name in self._discount_protected_fields()
        }

        values['state'] = previous_state

        return super(SaleOrder, self).write(values)

    def cancel_order(self):
        self.ensure_one()

        if (
            self.state == 'waiting for approval'
            and not self.discount_request_fingerprint
        ):
            raise UserError(_(
                "Este pedido anterior requiere revision manual."
            ))

        return self.action_cancel()
