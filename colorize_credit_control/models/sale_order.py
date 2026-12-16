from odoo import models, _
from odoo.exceptions import UserError
from odoo.tools import float_compare


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_confirm(self):
        for order in self:
            company = order.company_id
            currency = company.currency_id

            partner = order.partner_id.commercial_partner_id
            partner = partner.sudo().with_company(company)

            if not company.account_use_credit_limit:
                continue

            credit_limit = partner.credit_limit

            if credit_limit <= 0:
                continue

            pending_credit = partner.credit

            order_amount = order.currency_id._convert(
                order.amount_total,
                currency,
                company,
                order.date_order.date()
            )

            total_credit = pending_credit + order_amount

            if float_compare(
                total_credit,
                credit_limit,
                precision_rounding=currency.rounding
            ) > 0:

                raise UserError(_(
                    "COLORIZE - LIMITE DE CREDITO EXCEDIDO\n\n"
                    "Cliente: %s\n"
                    "Credito autorizado: %.2f %s\n"
                    "Saldo pendiente: %.2f\n"
                    "Nuevo pedido: %.2f\n"
                    "Total comprometido: %.2f\n"
                    "Credito excedido: %.2f\n\n"
                    "Solicite autorizacion al encargado de creditos."
                ) % (
                    partner.name,
                    credit_limit,
                    currency.name,
                    pending_credit,
                    order_amount,
                    total_credit,
                    total_credit - credit_limit
                ))

        return super().action_confirm()
