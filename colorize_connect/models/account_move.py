# -*- coding: utf-8 -*-

from odoo import models, _
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _check_colorize_fel_certifier(self):
        for move in self:
            if move.company_id.fel_gt_certifier in (
                False, 'external'
            ):
                raise ValidationError(_(
                    'Esta compañía utiliza facturación '
                    'FEL externa y no tiene un '
                    'certificador integrado configurado.'
                ))

    def _process_fel_gt_invoice(self, invoice_type, doc_type):
        self._check_colorize_fel_certifier()
        return super()._process_fel_gt_invoice(
            invoice_type, doc_type
        )

    def cancel_fel_gt_move(self):
        self._check_colorize_fel_certifier()
        return super().cancel_fel_gt_move()
