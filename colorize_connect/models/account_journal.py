# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    fel_gt_certifier = fields.Selection(
        selection_add=[
            ('external', 'Facturación FEL externa'),
        ],
    )

    @api.depends('company_id.fel_gt_certifier')
    def get_fel_gt_certifier(self):
        for journal in self:
            journal.fel_gt_certifier = (
                journal.company_id.fel_gt_certifier
            )

    @api.constrains('fel_gt_active', 'company_id')
    def _check_colorize_fel_configuration(self):
        for journal in self:
            if (
                journal.fel_gt_active
                and journal.company_id.fel_gt_certifier
                in (False, 'external')
            ):
                raise ValidationError(_(
                    'No puede activar la facturación FEL '
                    'sin configurar un certificador integrado.'
                ))
