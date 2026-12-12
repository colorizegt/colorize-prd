# -*- coding: utf-8 -*-

from odoo import api, models, _
from odoo.exceptions import AccessError


class ResPartner(models.Model):
    _inherit = 'res.partner'

    def _is_colorize_distributor(self):
        return self.env.user.has_group(
            'colorize_connect.group_distributor'
        )

    @api.model_create_multi
    def create(self, vals_list):
        if self._is_colorize_distributor():
            company = self.env.company
            vals_list = [dict(vals) for vals in vals_list]

            for vals in vals_list:
                company_id = vals.get('company_id')

                if company_id and company_id != company.id:
                    raise AccessError(_(
                        'Colorize Connect: No puede crear '
                        'contactos para otra compañía.'
                    ))

                vals['company_id'] = company.id

        return super().create(vals_list)

    def write(self, vals):
        if self._is_colorize_distributor():
            if 'company_id' in vals:
                company_id = vals['company_id']

                if not company_id:
                    raise AccessError(_(
                        'Colorize Connect: No está permitido '
                        'eliminar la compañía asignada '
                        'a un contacto.'
                    ))

                if any(
                    partner.company_id.id != company_id
                    for partner in self
                ):
                    raise AccessError(_(
                        'Colorize Connect: No está permitido '
                        'cambiar la compañía de un contacto.'
                    ))

        return super().write(vals)
