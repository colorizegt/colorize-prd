# -*- coding: utf-8 -*-

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute("""
        UPDATE res_company
        SET colorize_discount_control_enabled = TRUE
    """)

    _logger.info(
        "Colorize: Discount control preserved for %s companies.",
        cr.rowcount,
    )
