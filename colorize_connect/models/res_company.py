# -*- coding: utf-8 -*-

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    fel_gt_certifier = fields.Selection(
        selection_add=[
            ('external', 'Facturación FEL externa'),
        ],
        ondelete={
            'external': 'set null',
        },
    )
