from irgateway.zarinpal import ZarinpalClient
from irgateway.zarinpal.enums import Environment
import config

client = ZarinpalClient(
    merchant_id=config.ZARINPAL_MERCHANT_ID,
    environment=Environment.SANDBOX,
    config=None,
)

def create_payment(amount_toman, description, callback_url):
    try:
        payment = client.request(
            amount=amount_toman * 10,
            callback_url=callback_url,
            description=description,
        )
        return {"success": True, "url": payment.payment_url, "authority": payment.authority}
    except Exception as e:
        return {"success": False, "error": str(e)}

def verify_payment(authority, amount_toman):
    try:
        v = client.verify(authority=authority, amount=amount_toman * 10)
        if v.is_success:
            return {"success": True, "ref_id": v.ref_id}
        return {"success": False, "error": "Payment not verified"}
    except Exception as e:
        return {"success": False, "error": str(e)}
