# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class ResUsers(models.Model):
    _inherit = 'res.users'

    allow_discount = fields.Float(
        string='User Allow Discount',
        default=0.0,
        groups=(
            'sale_order_discount_approval_app.discount_approval_manager,'
            'base.group_system'
        ),
    )

    @api.constrains('allow_discount')
    def _check_allow_discount(self):
        for user in self:
            if not 0.0 <= user.allow_discount <= 100.0:
                raise ValidationError(_(
                    "El descuento permitido debe estar entre 0 y 100 por ciento."
                ))
