
# -*- coding: utf-8 -*-

import secrets

from datetime import timedelta
from psycopg2.errors import UniqueViolation
from werkzeug.security import generate_password_hash, check_password_hash

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare


class CreditAuthorization(models.Model):
    _name = 'colorize.credit.authorization'
    _description = 'Autorizacion de credito Colorize'
    _order = 'id desc'
    _check_company_auto = True

    order_id = fields.Many2one(
        'sale.order',
        string='Pedido de venta',
        required=True,
        readonly=True,
        check_company=True,
        ondelete='restrict',
    )

    company_id = fields.Many2one(
        'res.company',
        string='Compania',
        required=True,
        readonly=True,
    )

    partner_id = fields.Many2one(
        'res.partner',
        string='Cliente',
        required=True,
        readonly=True,
        check_company=True,
    )

    currency_id = fields.Many2one(
        'res.currency',
        string='Moneda',
        required=True,
        readonly=True,
    )

    amount_total = fields.Monetary(
        string='Importe autorizado',
        readonly=True,
    )

    exceeded_amount = fields.Monetary(
        string='Credito excedido',
        readonly=True,
    )

    approved_by = fields.Many2one(
        'res.users',
        string='Autorizado por',
        required=True,
        readonly=True,
    )

    approved_at = fields.Datetime(
        string='Fecha de autorizacion',
        default=fields.Datetime.now,
        readonly=True,
    )

    expires_at = fields.Datetime(
        string='Fecha de vencimiento',
        required=True,
        readonly=True,
    )

    code_hash = fields.Char(
        string='Codigo protegido',
        readonly=True,
        copy=False,
        groups='base.group_system',
    )

    failed_attempts = fields.Integer(
        string='Intentos fallidos',
        default=0,
        readonly=True,
    )

    used_at = fields.Datetime(
        string='Fecha de utilizacion',
        readonly=True,
    )

    used_by = fields.Many2one(
        'res.users',
        string='Utilizado por',
        readonly=True,
    )

    state = fields.Selection([
        ('approved', 'Autorizado'),
        ('used', 'Utilizado'),
        ('expired', 'Vencido'),
        ('cancelled', 'Cancelado'),
        ('blocked', 'Bloqueado'),
    ], string='Estado',
        default='approved',
        required=True,
        readonly=True,
    )

    def init(self):
        super().init()

        self.env.cr.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
                colorize_credit_authorization_one_active_idx
            ON colorize_credit_authorization (order_id)
            WHERE state = 'approved'
        """)

    @api.model_create_multi
    def create(self, vals_list):

        if not self.env.su:
            raise AccessError(_(
                "Las autorizaciones de credito solo pueden "
                "generarse mediante el proceso autorizado."
            ))

        return super().create(vals_list)

    def write(self, vals):

        if not self.env.su:
            raise AccessError(_(
                "No puede modificar directamente "
                "las autorizaciones de credito."
            ))

        return super().write(vals)

    def unlink(self):

        if not self.env.su:
            raise AccessError(_(
                "No puede eliminar el historial "
                "de autorizaciones de credito."
            ))

        return super().unlink()

    @api.model
    def _lock_credit_order(self, order):
        order.ensure_one()

        order.flush_recordset()

        self.env.cr.execute("""
            SELECT id
            FROM sale_order
            WHERE id = %s
            FOR UPDATE
        """, (order.id,))

        if not self.env.cr.fetchone():
            raise UserError(_(
                "El pedido ya no existe."
            ))

        order.invalidate_recordset()

    @api.model
    def _generate_authorization(self, order):

        if not self.env.user.has_group(
            'colorize_credit_control.group_credit_approver'
        ):
            raise AccessError(_(
                "No tiene permisos para autorizar creditos."
            ))

        order.ensure_one()

        order.check_access_rights('read')
        order.check_access_rule('read')

        self._lock_credit_order(order)

        order.check_access_rule('read')

        company = order.company_id

        if company not in self.env.companies:
            raise AccessError(_(
                "No tiene acceso a esta compania."
            ))

        if order.state not in ('draft', 'sent'):
            raise UserError(_(
                "Solo se pueden autorizar "
                "cotizaciones pendientes."
            ))

        if order.user_id.id == self.env.uid:
            raise AccessError(_(
                "No puede autorizar el credito "
                "de sus propios pedidos de venta."
            ))

        if not company.account_use_credit_limit:
            raise UserError(_(
                "El control de credito no esta habilitado."
            ))

        credit = order._get_colorize_credit_data()

        if credit['credit_limit'] <= 0:
            raise UserError(_(
                "El cliente no tiene un limite "
                "de credito positivo."
            ))

        if not credit['requires_authorization']:
            raise UserError(_(
                "Este pedido no requiere "
                "autorizacion de credito."
            ))

        currency = company.currency_id

        code = str(secrets.randbelow(1000000)).zfill(6)

        now = fields.Datetime.now()

        authorization_model = self.sudo().with_company(
            company
        )

        try:

            with self.env.cr.savepoint():

                previous_authorizations = (
                    authorization_model.search([
                        ('order_id', '=', order.id),
                        ('state', '=', 'approved'),
                    ])
                )

                previous_authorizations.write({
                    'state': 'cancelled',
                    'code_hash': False,
                })

                authorization = authorization_model.create({
                    'order_id': order.id,
                    'company_id': company.id,
                    'partner_id': order.partner_id.id,
                    'currency_id': currency.id,
                    'amount_total': credit['order_amount'],
                    'exceeded_amount': credit['exceeded_amount'],
                    'approved_by': self.env.uid,
                    'approved_at': now,
                    'expires_at': now + timedelta(minutes=30),
                    'code_hash': generate_password_hash(
                        code,
                        method='pbkdf2:sha256:600000',
                    ),
                    'failed_attempts': 0,
                    'state': 'approved',
                })

                authorization.flush_recordset()

        except UniqueViolation as error:

            if error.diag.constraint_name != (
                'colorize_credit_authorization_one_active_idx'
            ):
                raise

            raise UserError(_(
                "Se genero otra autorizacion para este pedido. "
                "Actualice la pantalla e intente nuevamente."
            ))

        return authorization.id, code

    @api.model
    def _validate_authorization(self, order, code):

        order.ensure_one()

        order.check_access_rights('write')
        order.check_access_rule('write')

        self._lock_credit_order(order)

        order.check_access_rule('write')

        company = order.company_id

        if company not in self.env.companies:
            raise AccessError(_(
                "No tiene acceso a esta compania."
            ))

        if order.state not in ('draft', 'sent'):
            return False, _(
                "El pedido ya no esta pendiente."
            )

        authorization = self.sudo().with_company(
            company
        ).search([
            ('order_id', '=', order.id),
            ('company_id', '=', company.id),
            ('state', '=', 'approved'),
        ], order='id desc', limit=1)

        if not authorization:
            return False, _(
                "No existe una autorizacion activa."
            )

        authorization.flush_recordset()

        self.env.cr.execute("""
            SELECT id
            FROM colorize_credit_authorization
            WHERE id = %s
            FOR UPDATE
        """, (authorization.id,))

        authorization.invalidate_recordset()

        if authorization.state != 'approved':
            return False, _(
                "La autorizacion ya no esta disponible."
            )

        now = fields.Datetime.now()

        if authorization.expires_at <= now:

            authorization.write({
                'state': 'expired',
                'code_hash': False,
            })

            return False, _(
                "El codigo de autorizacion ha vencido."
            )

        if authorization.failed_attempts >= 5:

            authorization.write({
                'state': 'blocked',
                'code_hash': False,
            })

            return False, _(
                "Autorizacion bloqueada."
            )

        if authorization.approved_by.id == self.env.uid:

            return False, _(
                "El usuario que autorizo el credito "
                "no puede utilizar su propio codigo."
            )

        if authorization.approved_by.id == order.user_id.id:

            authorization.write({
                'state': 'cancelled',
                'code_hash': False,
            })

            return False, _(
                "La autorizacion debe ser emitida por "
                "una persona distinta al vendedor."
            )

        currency = company.currency_id

        credit = order._get_colorize_credit_data()

        order_amount = credit['order_amount']

        if (
            authorization.partner_id != order.partner_id
            or authorization.currency_id != currency
            or float_compare(
                authorization.amount_total,
                order_amount,
                precision_rounding=currency.rounding,
            ) != 0
        ):

            authorization.write({
                'state': 'cancelled',
                'code_hash': False,
            })

            return False, _(
                "El pedido fue modificado. "
                "Solicite otro codigo."
            )

        if not credit['requires_authorization']:

            authorization.write({
                'state': 'cancelled',
                'code_hash': False,
            })

            return False, _(
                "El pedido ya no requiere autorizacion "
                "de credito. Cierre esta ventana "
                "y confirme el pedido normalmente."
            )

        if float_compare(
            credit['exceeded_amount'],
            authorization.exceeded_amount,
            precision_rounding=currency.rounding,
        ) > 0:

            authorization.write({
                'state': 'cancelled',
                'code_hash': False,
            })

            return False, _(
                "El credito excedido aumento. "
                "Solicite otro codigo."
            )

        code = str(code or '').strip()

        valid_code = (
            len(code) == 6
            and code.isascii()
            and code.isdigit()
            and bool(authorization.code_hash)
            and check_password_hash(
                authorization.code_hash,
                code,
            )
        )

        if not valid_code:

            attempts = authorization.failed_attempts + 1

            values = {
                'failed_attempts': attempts,
            }

            if attempts >= 5:

                values.update({
                    'state': 'blocked',
                    'code_hash': False,
                })

            authorization.write(values)

            if attempts >= 5:

                return False, _(
                    "Codigo bloqueado. "
                    "Solicite una nueva autorizacion."
                )

            return False, _(
                "Codigo incorrecto. "
                "Intentos restantes: %s"
            ) % (5 - attempts)

        authorization.write({
            'state': 'used',
            'used_at': now,
            'used_by': self.env.uid,
            'code_hash': False,
        })

        # COLORIZE: Registrar la autorizacion de credito validada.

        order.message_post(
            body=(
                "CREDITO AUTORIZADO Y VALIDADO | COLORIZE. "
                "Autorizado por: %s. "
                "Fecha de autorizacion (UTC): %s. "
                "Validado por: %s. "
                "Importe autorizado: %.2f %s. "
                "Credito excedido autorizado: %.2f %s."
            ) % (
                authorization.approved_by.name,
                fields.Datetime.to_string(
                    authorization.approved_at
                ),
                self.env.user.name,
                authorization.amount_total,
                authorization.currency_id.name,
                authorization.exceeded_amount,
                authorization.currency_id.name,
            ),
            message_type='comment',
            subtype_xmlid='mail.mt_note',
        )

        return True, _(
            "Autorizacion de credito validada."
        )
