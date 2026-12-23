# -*- coding: utf-8 -*-

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute("""
        UPDATE res_company
        SET colorize_credit_control_enabled = TRUE
    """)

    _logger.info(
        "Colorize: Credit control preserved for %s companies.",
        cr.rowcount,
    )
