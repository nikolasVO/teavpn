"""
OXYPAY Payment Integration
Supports: Card Payments (Visa/Mastercard), SBP (Russian Faster Payment System)
Documentation: https://docs.oxypay.kz
"""

import os
import httpx
import logging
from typing import Optional, Dict, Any
from datetime import datetime
import xml.etree.ElementTree as ET
from enum import Enum

logger = logging.getLogger(__name__)

# Configuration from environment
OXYPAY_API_KEY = os.environ.get("OXYPAY_API_KEY", "")  # secret key
OXYPAY_MERCHANT_ID = os.environ.get("OXYPAY_MERCHANT_ID", "")
OXYPAY_EXT_ENTITY_ID = os.environ.get("OXYPAY_EXT_ENTITY_ID", "")
OXYPAY_ACCOUNT = os.environ.get("OXYPAY_ACCOUNT", "")
OXYPAY_LOGIN = os.environ.get("OXYPAY_LOGIN", "")
OXYPAY_PASSWORD = os.environ.get("OXYPAY_PASSWORD", "")
OXYPAY_TEST_MODE = os.environ.get("OXYPAY_TEST_MODE", "true").lower() == "true"

# Currency conversion markup
CURRENCY_MARKUP = 0.05  # 5% markup on exchange rate

# API URLs - Production URL from documentation
OXYPAY_API_URL = "https://business.oxypay.kz/api/v1"
NBK_RATES_URL = "https://nationalbank.kz/rss/get_rates.cfm"
CBR_RATES_URL = "https://www.cbr.ru/scripts/XML_daily.asp"

# Cache for exchange rates
_exchange_rate_cache = {
    "usd_kzt": {"rate": None, "date": None},
    "usd_rub": {"rate": None, "date": None}
}


class PaymentMethod(str, Enum):
    CARD = "card"  # Visa/Mastercard via Oxypay
    SBP = "sbp"    # Russian Faster Payment System


def is_configured() -> bool:
    """Check if OXYPAY is configured"""
    return bool(OXYPAY_API_KEY) and bool(OXYPAY_MERCHANT_ID)


def get_headers() -> Dict[str, str]:
    """Get authentication headers for Oxypay API"""
    return {
        "Authorization": f"Bearer {OXYPAY_API_KEY}",
        "Content-Type": "application/json"
    }


def get_merchant_info() -> Dict[str, str]:
    """Get merchant identification info"""
    return {
        "merchant_id": OXYPAY_MERCHANT_ID,
        "ext_entity_id": OXYPAY_EXT_ENTITY_ID,
        "account": OXYPAY_ACCOUNT
    }


async def get_usd_to_kzt_rate() -> float:
    """
    Get USD to KZT exchange rate from National Bank of Kazakhstan + markup
    Returns rate with 5% markup applied
    """
    today = datetime.now().strftime("%d.%m.%Y")

    # Check cache
    if _exchange_rate_cache["usd_kzt"]["rate"] and _exchange_rate_cache["usd_kzt"]["date"] == today:
        return _exchange_rate_cache["usd_kzt"]["rate"]

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{NBK_RATES_URL}?fdate={today}",
                timeout=10.0
            )

            if response.status_code == 200:
                root = ET.fromstring(response.text)

                for item in root.findall('.//item'):
                    title = item.find('title')
                    if title is not None and title.text == 'USD':
                        description = item.find('description')
                        if description is not None:
                            base_rate = float(description.text)
                            rate_with_markup = base_rate * (1 + CURRENCY_MARKUP)

                            # Cache the rate
                            _exchange_rate_cache["usd_kzt"]["rate"] = rate_with_markup
                            _exchange_rate_cache["usd_kzt"]["date"] = today

                            logger.info(f"USD/KZT rate: {base_rate} + 5% = {rate_with_markup}")
                            return rate_with_markup

                logger.error("USD rate not found in NBK response")
    except Exception as e:
        logger.error(f"Failed to fetch NBK rate: {e}")

    # Fallback rate if API fails
    fallback_rate = 505.0 * (1 + CURRENCY_MARKUP)
    logger.warning(f"Using fallback USD/KZT rate: {fallback_rate}")
    return fallback_rate


async def get_usd_to_rub_rate() -> float:
    """
    Get USD to RUB exchange rate from Central Bank of Russia + markup
    Returns rate with 5% markup applied
    """
    today = datetime.now().strftime("%Y-%m-%d")

    # Check cache
    if _exchange_rate_cache["usd_rub"]["rate"] and _exchange_rate_cache["usd_rub"]["date"] == today:
        return _exchange_rate_cache["usd_rub"]["rate"]

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(CBR_RATES_URL, timeout=10.0)

            if response.status_code == 200:
                root = ET.fromstring(response.content)

                for valute in root.findall('.//Valute'):
                    char_code = valute.find('CharCode')
                    if char_code is not None and char_code.text == 'USD':
                        value_elem = valute.find('Value')
                        if value_elem is not None:
                            # CBR uses comma as decimal separator
                            base_rate = float(value_elem.text.replace(',', '.'))
                            rate_with_markup = base_rate * (1 + CURRENCY_MARKUP)

                            # Cache the rate
                            _exchange_rate_cache["usd_rub"]["rate"] = rate_with_markup
                            _exchange_rate_cache["usd_rub"]["date"] = today

                            logger.info(f"USD/RUB rate: {base_rate} + 5% = {rate_with_markup}")
                            return rate_with_markup

                logger.error("USD rate not found in CBR response")
    except Exception as e:
        logger.error(f"Failed to fetch CBR rate: {e}")

    # Fallback rate if API fails
    fallback_rate = 95.0 * (1 + CURRENCY_MARKUP)
    logger.warning(f"Using fallback USD/RUB rate: {fallback_rate}")
    return fallback_rate


async def create_card_payment(
    amount_usd: float,
    order_id: str,
    success_url: str,
    fail_url: str,
    callback_url: str,
    customer_email: str,
    description: Optional[str] = None
) -> Dict[str, Any]:
    """
    Create a card payment (Visa/Mastercard) via Oxypay
    Uses RUB currency with USD to RUB conversion (KZT not supported by current API key)

    Args:
        amount_usd: Amount in USD
        order_id: Unique order identifier
        success_url: URL to redirect on success
        fail_url: URL to redirect on failure
        callback_url: Server callback URL for payment notifications
        customer_email: Customer email (REQUIRED)
        description: Optional payment description

    Returns:
        Dict with payment details and URLs
    """
    if not is_configured():
        raise ValueError("OXYPAY is not configured. Set OXYPAY_API_KEY")

    if not customer_email:
        raise ValueError("Customer email is required for card payments")

    # Convert USD to RUB (KZT not supported by current API key)
    exchange_rate = await get_usd_to_rub_rate()
    # Amount in kopeks (cents)
    amount_rub = int(round(amount_usd * exchange_rate * 100))

    logger.info(f"Card payment: ${amount_usd} USD = {amount_rub/100} RUB (rate: {exchange_rate})")

    payload = {
        "product": description or f"VPN TEA Subscription",
        "amount": amount_rub,
        "currency": "RUB",
        "redirectSuccessUrl": success_url,
        "redirectFailUrl": fail_url,
        "callbackUrl": callback_url,
        "orderNumber": order_id,
        "extraReturnParam": order_id,
        "locale": "ru",
        "customer": {
            "email": customer_email
        }
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{OXYPAY_API_URL}/payments",
                headers=get_headers(),
                json=payload,
                timeout=30.0
            )

            logger.info(f"Oxypay card response: {response.status_code} - {response.text[:500]}")

            if response.status_code == 200:
                data = response.json()

                if data.get("success"):
                    # Get the card payment URL (bank_card provider)
                    processing_url = data.get("processingUrl")
                    selector_url = data.get("selectorUrl")

                    # processingUrl can be a string or array of provider objects
                    payment_url = None
                    if isinstance(processing_url, list):
                        for provider in processing_url:
                            if isinstance(provider, dict) and "bank_card" in provider:
                                payment_url = provider["bank_card"]
                                break
                        if not payment_url and processing_url:
                            # Take first available
                            first = processing_url[0]
                            if isinstance(first, dict):
                                payment_url = list(first.values())[0]
                    elif isinstance(processing_url, str):
                        payment_url = processing_url

                    # Fallback to selector URL
                    if not payment_url:
                        payment_url = selector_url

                    return {
                        "success": True,
                        "payment_id": data.get("token"),
                        "payment_url": payment_url,
                        "selector_url": selector_url,
                        "amount_usd": amount_usd,
                        "amount_rub": amount_rub / 100,
                        "exchange_rate": exchange_rate,
                        "method": PaymentMethod.CARD
                    }
                else:
                    errors = data.get("errors", [])
                    return {
                        "success": False,
                        "error": str(errors),
                        "raw": data
                    }
            else:
                logger.error(f"OXYPAY card error: {response.status_code} - {response.text}")
                return {
                    "success": False,
                    "error": response.text,
                    "status_code": response.status_code
                }

    except Exception as e:
        logger.error(f"OXYPAY card request failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


async def create_sbp_payment(
    amount_usd: float,
    order_id: str,
    success_url: str,
    fail_url: str,
    callback_url: str,
    customer_email: str,
    description: Optional[str] = None
) -> Dict[str, Any]:
    """
    Create an SBP (Faster Payment System) payment via Oxypay
    Uses RUB currency with USD to RUB conversion

    Args:
        amount_usd: Amount in USD
        order_id: Unique order identifier
        success_url: URL to redirect on success
        fail_url: URL to redirect on failure
        callback_url: Server callback URL for payment notifications
        customer_email: Customer email (REQUIRED for SBP)
        description: Optional payment description

    Returns:
        Dict with payment details and URLs
    """
    if not is_configured():
        raise ValueError("OXYPAY is not configured. Set OXYPAY_API_KEY")

    if not customer_email:
        raise ValueError("Customer email is required for SBP payments")

    # Convert USD to RUB
    exchange_rate = await get_usd_to_rub_rate()
    # Amount in kopeks (cents)
    amount_rub = int(round(amount_usd * exchange_rate * 100))

    logger.info(f"SBP payment: ${amount_usd} USD = {amount_rub/100} RUB (rate: {exchange_rate})")

    payload = {
        "product": description or f"VPN TEA Subscription",
        "amount": amount_rub,
        "currency": "RUB",
        "redirectSuccessUrl": success_url,
        "redirectFailUrl": fail_url,
        "callbackUrl": callback_url,
        "orderNumber": order_id,
        "extraReturnParam": order_id,
        "locale": "ru",
        "customer": {
            "email": customer_email
        }
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{OXYPAY_API_URL}/payments",
                headers=get_headers(),
                json=payload,
                timeout=30.0
            )

            logger.info(f"Oxypay SBP response: {response.status_code} - {response.text[:500]}")

            if response.status_code == 200:
                data = response.json()

                if data.get("success"):
                    processing_url = data.get("processingUrl")
                    selector_url = data.get("selectorUrl")

                    # For SBP, processing URL might be array or string
                    payment_url = selector_url
                    if isinstance(processing_url, list) and processing_url:
                        first = processing_url[0]
                        if isinstance(first, dict):
                            payment_url = list(first.values())[0]
                        elif isinstance(first, str):
                            payment_url = first
                    elif isinstance(processing_url, str):
                        payment_url = processing_url

                    return {
                        "success": True,
                        "payment_id": data.get("token"),
                        "payment_url": payment_url,
                        "selector_url": selector_url,
                        "amount_usd": amount_usd,
                        "amount_rub": amount_rub / 100,
                        "exchange_rate": exchange_rate,
                        "method": PaymentMethod.SBP
                    }
                else:
                    errors = data.get("errors", [])
                    return {
                        "success": False,
                        "error": str(errors),
                        "raw": data
                    }
            else:
                logger.error(f"OXYPAY SBP error: {response.status_code} - {response.text}")
                return {
                    "success": False,
                    "error": response.text,
                    "status_code": response.status_code
                }

    except Exception as e:
        logger.error(f"OXYPAY SBP request failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


async def create_payment(
    amount_usd: float,
    order_id: str,
    success_url: str,
    fail_url: str,
    callback_url: str,
    payment_method: PaymentMethod = PaymentMethod.CARD,
    customer_email: Optional[str] = None,
    description: Optional[str] = None
) -> Dict[str, Any]:
    """
    Create a payment with the specified method

    Args:
        amount_usd: Amount in USD
        order_id: Unique order identifier
        success_url: URL to redirect on success
        fail_url: URL to redirect on failure
        callback_url: Server callback URL
        payment_method: CARD or SBP
        customer_email: Customer email (required for SBP)
        description: Payment description

    Returns:
        Dict with payment details
    """
    if payment_method == PaymentMethod.SBP:
        return await create_sbp_payment(
            amount_usd=amount_usd,
            order_id=order_id,
            success_url=success_url,
            fail_url=fail_url,
            callback_url=callback_url,
            customer_email=customer_email,
            description=description
        )
    else:
        return await create_card_payment(
            amount_usd=amount_usd,
            order_id=order_id,
            success_url=success_url,
            fail_url=fail_url,
            callback_url=callback_url,
            customer_email=customer_email,
            description=description
        )


async def get_payment_status(payment_token: str) -> Dict[str, Any]:
    """
    Get payment status by token

    Args:
        payment_token: OXYPAY payment token

    Returns:
        Dict with payment status
    """
    if not is_configured():
        raise ValueError("OXYPAY is not configured")

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{OXYPAY_API_URL}/payments/{payment_token}",
                headers=get_headers(),
                timeout=30.0
            )

            if response.status_code == 200:
                data = response.json()
                return {
                    "success": data.get("success", False),
                    "payment": data.get("payment", {}),
                    "raw": data
                }
            else:
                return {
                    "success": False,
                    "error": response.text
                }

    except Exception as e:
        logger.error(f"OXYPAY status check failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


def parse_webhook(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Parse webhook notification from OXYPAY

    Expected format (from notification):
    {
        "token": "payment token",
        "type": "payment | payout",
        "status": "pending | approved | declined",
        "extraReturnParam": "order_id",
        "orderNumber": "order_id",
        "amount": "amount in cents",
        "currency": "currency",
        ...
    }
    """
    return {
        "token": payload.get("token"),
        "type": payload.get("type"),
        "status": payload.get("status"),
        "order_id": payload.get("orderNumber") or payload.get("extraReturnParam"),
        "amount": payload.get("amount"),
        "currency": payload.get("currency"),
        "raw": payload
    }


def is_payment_successful(webhook_data: Dict[str, Any]) -> bool:
    """Check if payment was successful based on webhook data"""
    status = webhook_data.get("status", "").lower()
    return status in ["approved", "accepted", "success"]


# Test cards for sandbox
TEST_CARDS = {
    "success_3ds": {
        "pan": "4617611794313933",
        "description": "CONFIRMED as 3-D Secure transaction"
    },
    "declined_3ds": {
        "pan": "4626233193837898",
        "description": "DECLINED as 3-D Secure transaction"
    },
    "success_non_3ds": {
        "pan": "4392963203551251",
        "description": "CONFIRMED as non 3-D Secure transaction"
    },
    "declined_non_3ds": {
        "pan": "4730198364688516",
        "description": "DECLINED as non 3-D Secure transaction"
    }
}
