# -*- coding: utf-8 -*-

{
    'name': 'Colorize Credit Control',
    'version': '17.0.1.2.0',
    'summary': 'Control de credito y autorizacion de ventas',
    'author': 'NANO PAINT, S.A.',
    'category': 'Sales',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'account',
        'sale_management',
        'sale_order_discount_approval_app',
    ],
    'data': [
        'security/credit_security.xml',
        'security/ir.model.access.csv',
        'wizard/credit_authorization_wizard_views.xml',
        'views/sale_order_views.xml',
        'views/res_company_views.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}
