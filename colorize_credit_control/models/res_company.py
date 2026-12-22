# -*- coding: utf-8 -*-

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    colorize_credit_control_enabled = fields.Boolean(
        string='Control obligatorio de credito',
        default=False,
        groups='base.group_system',
        help=(
            'Exige un codigo de autorizacion cuando '
            'el pedido supera el limite de credito '
            'autorizado del cliente.'
        ),
    )
