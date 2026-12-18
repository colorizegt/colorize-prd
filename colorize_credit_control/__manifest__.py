{
    'name': 'Colorize Credit Control',
    'version': '17.0.1.0.0',
    'summary': 'Control de credito y autorizacion de ventas',
    'author': 'NANO PAINT, S.A.',
    'category': 'Sales',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'account',
        'sale_management',
    ],
    'data': [
        'security/credit_security.xml',
        'security/ir.model.access.csv',
        'wizard/credit_authorization_wizard_views.xml',
        'views/sale_order_views.xml',
    ],
    'installable': False,
    'application': True,
    'auto_install': False,
}
