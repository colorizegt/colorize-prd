# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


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

    colorize_discount_approver_ids = fields.Many2many(
        'res.users',
        'colorize_company_discount_approver_rel',
        'company_id',
        'user_id',
        string='Encargados de autorizar descuentos',
        groups='base.group_system',
        copy=False,
        help=(
            'Cualquiera de los usuarios configurados puede autorizar '
            'una solicitud de descuento de esta compania, siempre '
            'que no sea el vendedor ni quien solicito la autorizacion.'
        ),
    )

    @api.constrains('colorize_discount_approver_ids')
    def _check_colorize_discount_approvers(self):
        for company in self:
            for approver in company.sudo().colorize_discount_approver_ids:
                if (
                    not approver.active
                    or approver.share
                    or company not in approver.company_ids
                    or not approver.email
                    or not approver.with_user(approver.id).has_group(
                        'sale_order_discount_approval_app.discount_approval_manager'
                    )
                ):
                    raise ValidationError(_(
                        'El encargado %s debe ser un usuario interno activo, '
                        'pertenecer a esta compania, tener correo electronico '
                        'y el permiso de autorizacion de descuentos.'
                    ) % approver.name)
