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

    discount_company_approver_ids = fields.Many2many(
        'res.users',
        string='Encargados de autorizar descuentos',
        compute='_compute_discount_company_approvers',
        compute_sudo=True,
        readonly=True,
    )

    discount_request_approver_ids = fields.Many2many(
        'res.users',
        'colorize_order_discount_approver_rel',
        'order_id',
        'user_id',
        string='Encargados de esta solicitud',
        readonly=True,
        copy=False,
    )

    @api.depends('company_id', 'company_id.colorize_discount_approver_ids')
    def _compute_discount_company_approvers(self):
        for order in self:
            order.discount_company_approver_ids = (
                order.company_id.sudo().colorize_discount_approver_ids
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
            'discount_request_approver_ids',
        }

    def _discount_clear_values(self):
        values = {
            name: False
            for name in self._discount_protected_fields()
        }
        values['discount_request_approver_ids'] = [(5, 0, 0)]
        return values

    def _discount_lock_order(self):
        self.ensure_one()
        self.flush_recordset()
        self.env.cr.execute(
            "SELECT id FROM sale_order WHERE id = %s FOR UPDATE",
            (self.id,),
        )
        if not self.env.cr.fetchone():
            raise UserError(_("El pedido ya no existe."))
        self.invalidate_recordset()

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
            if vals.get('discount_company_approver_ids'):
                raise AccessError(_(
                    "Los autorizadores se configuran en la compania."
                ))
            vals.pop('discount_company_approver_ids', None)
            vals.update(self._discount_clear_values())
            vals['email_id'] = False

        return super().create(vals_list)

    def write(self, vals):
        if 'email_id' in vals and any(
            order.email_id.id != (vals['email_id'] or False)
            for order in self
        ):
            raise AccessError(_(
                "Los autorizadores se configuran en la compania."
            ))

        if (
            'discount_company_approver_ids' in vals
            or self._discount_protected_fields().intersection(vals)
        ):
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
            vals.update(self._discount_clear_values())

        return super().write(vals)

    def _discount_fingerprint(self, request_approver_ids=None):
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

        # Preserve fingerprints created by the previous, single-approver flow.
        if request_approver_ids is None:
            request_approver_ids = self.discount_request_approver_ids.ids
        if request_approver_ids:
            data['request_approvers'] = sorted(request_approver_ids)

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
        self._discount_lock_order()
        self.check_access_rule('write')

        if self.state not in ('draft', 'sent'):
            raise UserError(_(
                "El pedido no esta pendiente de confirmacion."
            ))

        if not self._discount_requires_approval():
            return False

        company = self.company_id.sudo()
        configured = company.colorize_discount_approver_ids

        if not configured:
            raise UserError(_(
                "Configure los encargados de autorizar descuentos "
                "en el control comercial de esta compania."
            ))

        eligible = self.env['res.users'].sudo().browse()

        for approver in configured:
            if (
                not approver.active
                or approver.share
                or not approver.email
                or company not in approver.company_ids
                or approver.id in (self.env.uid, self.user_id.id)
            ):
                continue

            approver_order = self.with_user(approver.id).with_context(
                allowed_company_ids=[company.id]
            )

            if not approver_order.env.user.has_group(
                'sale_order_discount_approval_app.discount_approval_manager'
            ):
                continue

            try:
                approver_order.check_access_rights('write')
                approver_order.check_access_rule('write')
            except AccessError:
                continue

            eligible |= approver

        if not eligible:
            raise UserError(_(
                "No hay encargados de descuentos habilitados para "
                "autorizar este pedido. Revise los permisos y la "
                "configuracion de la compania. No se permite "
                "autorizar descuentos propios."
            ))

        super(SaleOrder, self).write({
            'discount_approved': False,
            'discount_approved_at': False,
            'discount_approval_fingerprint': False,
            'discount_request_approver_ids': [(6, 0, eligible.ids)],
            'discount_request_fingerprint':
                self._discount_fingerprint(eligible.ids),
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
            email_values={
                'email_to': False,
                'email_cc': False,
                'recipient_ids': [(6, 0, eligible.partner_id.ids)],
            },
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
        self._discount_lock_order()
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

        assigned = self.discount_request_approver_ids.sudo()
        current_user = self.env.user.sudo()
        company = self.company_id.sudo()

        if (
            company not in current_user.company_ids
            or not current_user.active
            or current_user.share
        ):
            raise AccessError(_(
                "No tiene permiso para autorizar en esta compania."
            ))

        if assigned:
            if (
                current_user not in assigned
                or current_user not in company.colorize_discount_approver_ids
            ):
                raise AccessError(_(
                    "No esta asignado a esta solicitud de descuento."
                ))
        elif self.email_id.id != self.env.uid:
            # Compatibilidad con solicitudes del flujo anterior.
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

        max_discount = max(
            (line.discount for line in self.order_line
             if not line.display_type),
            default=0.0,
        )
        self.message_post(
            body=(
                "DESCUENTO AUTORIZADO | COLORIZE. "
                "Autorizado por: %s. "
                "Descuento máximo aprobado por línea: %.2f%%."
            ) % (self.env.user.name, max_discount),
            message_type='comment',
            subtype_xmlid='mail.mt_note',
        )

        return True

    def action_discount_reset(self):
        self.ensure_one()

        self.check_access_rights('write')
        self.check_access_rule('write')
        self._discount_lock_order()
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

        values = self._discount_clear_values()
        values['state'] = previous_state

        return super(SaleOrder, self).write(values)

    def cancel_order(self):
        self.ensure_one()
        self.check_access_rights('write')
        self.check_access_rule('write')
        self._discount_lock_order()
        self.check_access_rule('write')

        if (
            self.state == 'waiting for approval'
            and not self.discount_request_fingerprint
        ):
            raise UserError(_(
                "Este pedido anterior requiere revision manual."
            ))

        return self.action_cancel()
