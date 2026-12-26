from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select

from admin_framework.core.constants import SUPERADMIN_ROLE_CODE, MenuType, Status
from admin_framework.db.session import SessionLocal
from admin_framework.models.associations import role_menu
from admin_framework.models.menu import Menu
from admin_framework.models.role import Role
from admin_framework.services.seed import _upsert_menus


PAYMENT_MENUS = [
    {
        "name": "支付运营",
        "type": MenuType.DIR,
        "path": "/payment",
        "icon": "Money",
        "sort": 2,
        "children": [
            {
                "name": "商户审核",
                "type": MenuType.MENU,
                "path": "/payment/merchants",
                "component": "payment/merchants/index",
                "icon": "OfficeBuilding",
                "permission": "payment:merchant:list",
                "sort": 1,
                "buttons": [
                    ("审核/暂停商户", "payment:merchant:review"),
                    ("修改佣金费率", "payment:merchant:rate"),
                ],
            },
            {
                "name": "商户用户",
                "type": MenuType.MENU,
                "path": "/payment/merchant-users",
                "component": "payment/merchant-users/index",
                "icon": "UserFilled",
                "permission": "payment:merchant_user:list",
                "sort": 2,
                "buttons": [
                    ("停用/启用商户用户", "payment:merchant_user:manage"),
                    ("修改/重置商户用户密码", "payment:merchant_user:password"),
                ],
            },
            {
                "name": "支付渠道",
                "type": MenuType.MENU,
                "path": "/payment/channels",
                "component": "payment/channels/index",
                "icon": "Connection",
                "permission": "payment:channel:list",
                "sort": 3,
                "buttons": [("调整渠道", "payment:channel:manage")],
            },
            {
                "name": "应用概览",
                "type": MenuType.MENU,
                "path": "/payment/apps",
                "component": "payment/apps/index",
                "icon": "Grid",
                "permission": "payment:app:list",
                "sort": 4,
            },
            {
                "name": "支付订单",
                "type": MenuType.MENU,
                "path": "/payment/payments",
                "component": "payment/payments/index",
                "icon": "Tickets",
                "permission": "payment:payment:list",
                "sort": 5,
                "buttons": [("平台发起退款", "payment:refund:create")],
            },
            {
                "name": "退款记录",
                "type": MenuType.MENU,
                "path": "/payment/refunds",
                "component": "payment/refunds/index",
                "icon": "RefreshLeft",
                "permission": "payment:refund:list",
                "sort": 6,
            },
            {
                "name": "异步通知监控",
                "type": MenuType.MENU,
                "path": "/payment/notifications",
                "component": "payment/notifications/index",
                "icon": "Bell",
                "permission": "payment:notification:list",
                "sort": 7,
                "buttons": [("重发通知", "payment:notification:resend")],
            },
            {
                "name": "二维码资产",
                "type": MenuType.MENU,
                "path": "/payment/qrcodes",
                "component": "payment/qrcodes/index",
                "icon": "Picture",
                "permission": "payment:qrcode:list",
                "sort": 10,
                "buttons": [("管理二维码", "payment:qrcode:manage")],
            },
            {
                "name": "数据统计",
                "type": MenuType.MENU,
                "path": "/payment/statistics",
                "component": "payment/statistics/index",
                "icon": "TrendCharts",
                "permission": "payment:statistics:view",
                "sort": 11,
            },
            {
                "name": "业务审计",
                "type": MenuType.MENU,
                "path": "/payment/audit",
                "component": "payment/audit/index",
                "icon": "Document",
                "permission": "payment:audit:list",
                "sort": 12,
            },
            {
                "name": "AppPush 监控",
                "type": MenuType.MENU,
                "path": "/payment/app-push",
                "component": "payment/app-push/index",
                "icon": "Cellphone",
                "permission": "payment:app_push:list",
                "sort": 8,
            },
            {
                "name": "商户账户",
                "type": MenuType.MENU,
                "path": "/payment/wallets",
                "component": "payment/wallets/index",
                "icon": "Wallet",
                "permission": "payment:wallet:list",
                "sort": 13,
                "buttons": [("手工充值与赠送", "payment:wallet:manage")],
            },
            {
                "name": "充值设置",
                "type": MenuType.MENU,
                "path": "/payment/recharge-settings",
                "component": "payment/recharge-settings/index",
                "icon": "CreditCard",
                "permission": "payment:recharge:config",
                "sort": 14,
            },
            {
                "name": "AppPush 协议说明",
                "type": MenuType.MENU,
                "path": "/payment/app-push-protocol",
                "component": "payment/app-push-protocol/index",
                "icon": "Lock",
                "permission": "payment:app_push:docs",
                "sort": 9,
            },
        ],
    }
]

DASHBOARD_MENU = {
    "name": "运营总览",
    "type": MenuType.MENU,
    "path": "/dashboard",
    "component": "payment/dashboard/index",
    "icon": "Odometer",
    "permission": "payment:dashboard:view",
    "sort": 1,
}


def seed_payment_menus() -> None:
    with SessionLocal() as db:
        # 首次建菜单时统计节点误用了总览权限，这里按路径/组件兜底恢复总览菜单。
        dashboard = db.scalar(select(Menu).where(Menu.component == "dashboard/index"))
        if dashboard is None:
            dashboard = db.scalar(select(Menu).where(Menu.permission == "payment:dashboard:view"))
        if dashboard is not None:
            dashboard.name = "运营总览"
            dashboard.type = MenuType.MENU
            dashboard.path = "/dashboard"
            dashboard.component = "payment/dashboard/index"
            dashboard.icon = "Odometer"
            dashboard.permission = "payment:dashboard:view"
            dashboard.sort = 1
            dashboard.visible = True
            dashboard.status = Status.ENABLED
            dashboard.keep_alive = True
        # 纠正早期共享权限导致统计菜单覆盖总览的遗留记录。
        misplaced = db.scalar(
            select(Menu).where(
                Menu.path == "/payment/statistics",
                Menu.component == "payment/statistics/index",
            )
        )
        if misplaced is not None and misplaced.permission == "payment:dashboard:view":
            misplaced.permission = "payment:statistics:view"
        # 框架内置系统管理排在支付运营之后。
        system = db.scalar(select(Menu).where(Menu.path == "/system"))
        if system is not None:
            system.sort = 20
        menu_ids = _upsert_menus(db, [DASHBOARD_MENU])
        menu_ids |= _upsert_menus(db, PAYMENT_MENUS)
        role = db.scalar(select(Role).where(Role.code == SUPERADMIN_ROLE_CODE))
        if role is not None:
            existing = set(
                db.scalars(select(role_menu.c.menu_id).where(role_menu.c.role_id == role.id))
            )
            for menu_id in menu_ids - existing:
                db.execute(role_menu.insert().values(role_id=role.id, menu_id=menu_id))
        db.commit()
        print(f"payment menus ready: {len(menu_ids)}")


if __name__ == "__main__":
    seed_payment_menus()
