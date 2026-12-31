<?xml version="1.0" encoding="UTF-8"?>
<odoo>
    <data>

        <record id="sale_order_from_view" model="ir.ui.view">

            <field name="name">sale.order.form</field>
            <field name="model">sale.order</field>
            <field name="inherit_id" ref="sale.view_order_form"/>
            <field name="priority">99</field>

            <field name="arch" type="xml">

                <xpath expr="//header/field[@name='state']"
                       position="attributes">
                    <attribute name="statusbar_visible">draft,sent,waiting for approval,sale</attribute>
                </xpath>

                <xpath expr="//field[@name='user_id']"
                       position="after">

                    <field name="discount_company_approver_ids"
                           string="Encargados de autorizar descuentos"
                           widget="many2many_tags"
                           readonly="1"
                           options="{'no_create': True, 'no_open': True}"
                           invisible="state not in ('draft', 'sent') or discount_approved"/>

                    <field name="discount_request_approver_ids"
                           string="Encargados de esta solicitud"
                           widget="many2many_tags"
                           readonly="1"
                           options="{'no_create': True, 'no_open': True}"
                           invisible="not discount_request_approver_ids or (state in ('draft', 'sent') and not discount_approved)"/>

                    <field name="email_id"
                           string="Encargado de solicitud anterior"
                           readonly="1"
                           options="{'no_create': True, 'no_open': True}"
                           invisible="not email_id or discount_request_approver_ids"/>

                </xpath>

                <xpath expr="//field[@name='client_order_ref']"
                       position="after">

                    <field name="discount_approved"
                           string="Descuento autorizado por"
                           readonly="1"
                           invisible="not discount_approved"/>

                    <field name="discount_approved_at"
                           string="Fecha de autorizacion"
                           readonly="1"
                           invisible="not discount_approved"/>

                    <field name="discount_request_fingerprint"
                           invisible="1"/>

                </xpath>

                <xpath expr="//header" position="inside">

                    <button name="button_approve"
                            string="Autorizar descuento"
                            type="object"
                            class="oe_highlight"
                            groups="sale_order_discount_approval_app.discount_approval_manager"
                            invisible="state != 'waiting for approval' or not discount_request_fingerprint"/>

                    <button name="action_discount_reset"
                            string="Volver a cotizacion"
                            type="object"
                            class="btn-secondary"
                            invisible="state != 'waiting for approval' or not discount_request_fingerprint"/>

                    <button name="cancel_order"
                            string="Cancelar pedido"
                            type="object"
                            invisible="state != 'waiting for approval' or not discount_request_fingerprint"/>

                </xpath>

            </field>

        </record>

    </data>
</odoo>
