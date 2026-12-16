import secrets

from datetime import timedelta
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

        company = order.company_id

        if company not in self.env.companies:
            raise AccessError(_(
                "No tiene acceso a esta compania."
            ))

        if order.state not in ('draft', 'sent'):
            raise UserError(_(
                "Solo se pueden autorizar cotizaciones pendientes."
            ))

        if not company.account_use_credit_limit:
            raise UserError(_(
                "El control de credito no esta habilitado."
            ))

        currency = company.currency_id

        partner = order.partner_id.commercial_partner_id
        partner = partner.sudo().with_company(company)

        credit_limit = partner.credit_limit

        if credit_limit <= 0:
            raise UserError(_(
                "El cliente no tiene un limite de credito positivo."
            ))

        pending_credit = partner.credit

        order_amount = order.currency_id._convert(
            order.amount_total,
            currency,
            company,
            order.date_order.date(),
        )

        exceeded_amount = (
            pending_credit + order_amount - credit_limit
        )

        if float_compare(
            exceeded_amount,
            0.0,
            precision_rounding=currency.rounding,
        ) <= 0:
            raise UserError(_(
                "Este pedido no requiere autorizacion de credito."
            ))

        code = str(secrets.randbelow(1000000)).zfill(6)

        now = fields.Datetime.now()

        authorization_model = self.sudo().with_company(company)

        previous_authorizations = authorization_model.search([
            ('order_id', '=', order.id),
            ('company_id', '=', company.id),
            ('state', '=', 'approved'),
        ])

        previous_authorizations.write({
            'state': 'cancelled',
            'code_hash': False,
        })

        authorization = authorization_model.create({
            'order_id': order.id,
            'company_id': company.id,
            'partner_id': order.partner_id.id,
            'currency_id': currency.id,
            'amount_total': order_amount,
            'exceeded_amount': exceeded_amount,
            'approved_by': self.env.user.id,
            'approved_at': now,
            'expires_at': now + timedelta(minutes=30),
            'code_hash': generate_password_hash(
                code,
                method='pbkdf2:sha256:600000',
            ),
            'failed_attempts': 0,
            'state': 'approved',
        })

        return authorization.id, code

    @api.model
    def _validate_authorization(self, order, code):
        order.ensure_one()
        order.check_access_rights('write')
        order.check_access_rule('write')

        company = order.company_id

        if company not in self.env.companies:
            raise AccessError(_(
                "No tiene acceso a esta compania."
            ))

        if order.state not in ('draft', 'sent'):
            return False, _("El pedido ya no esta pendiente.")

        authorization = self.sudo().with_company(company).search([
            ('order_id', '=', order.id),
            ('company_id', '=', company.id),
            ('state', '=', 'approved'),
        ], order='id desc', limit=1)

        if not authorization:
            return False, _(
                "No existe una autorizacion activa."
            )

        authorization.flush_recordset()

        self.env.cr.execute(
            """
            SELECT id
            FROM colorize_credit_authorization
            WHERE id = %s
            FOR UPDATE
            """,
            (authorization.id,),
        )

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

        currency = company.currency_id

        order_amount = order.currency_id._convert(
            order.amount_total,
            currency,
            company,
            order.date_order.date(),
        )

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
                "El pedido fue modificado. Solicite otro codigo."
            )

        partner = order.partner_id.commercial_partner_id
        partner = partner.sudo().with_company(company)

        exceeded_amount = (
            partner.credit
            + order_amount
            - partner.credit_limit
        )

        if float_compare(
            exceeded_amount,
            authorization.exceeded_amount,
            precision_rounding=currency.rounding,
        ) > 0:
            authorization.write({
                'state': 'cancelled',
                'code_hash': False,
            })
            return False, _(
                "El credito excedido aumento. Solicite otro codigo."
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
                    "Codigo bloqueado. Solicite una nueva autorizacion."
                )

            return False, _(
                "Codigo incorrecto. Intentos restantes: %s"
            ) % (5 - attempts)

        authorization.write({
            'state': 'used',
            'used_at': now,
            'used_by': self.env.user.id,
            'code_hash': False,
        })

        return True, _("Autorizacion de credito validada.")
