# -*- coding: utf-8 -*-

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    colorize_discount_control_enabled = fields.Boolean(
        string='Control obligatorio de descuentos',
        default=False,
        groups='base.group_system',
        help=(
            'Exige autorizacion cuando el descuento '
            'supera el limite permitido del vendedor.'
        ),
    )
