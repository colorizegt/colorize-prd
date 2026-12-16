from odoo import fields, models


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
