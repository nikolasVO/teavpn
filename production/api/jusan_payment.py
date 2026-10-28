"""
JUSAN Bank ECOM Payment Integration
Kazakhstan payment gateway for VPN TEA

Based on official JUSAN documentation:
- Payment URL: https://ecom.jysanbank.kz/ecom/api
- Signature: SHA512 with parameters separated by ';'
- Test merchant: ECOMMTESTJYSAN
"""

import hashlib
import os
import logging
import httpx
import re
from datetime import datetime
from typing import Optional, Dict, Any
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

# JUSAN ECOM Configuration
JUSAN_MERCHANT = os.environ.get('JUSAN_MERCHANT', '')
JUSAN_TERMINAL = os.environ.get('JUSAN_TERMINAL', '')
JUSAN_SHARED_SECRET = os.environ.get('JUSAN_SHARED_SECRET', '')

# URLs
JUSAN_PAYMENT_URL = "https://ecom.jysanbank.kz/ecom/api"
JUSAN_API_URL = "https://jpay.jysanbank.kz/ecom/api"

# Test mode flag
JUSAN_TEST_MODE = os.environ.get('JUSAN_TEST_MODE', 'true').lower() == 'true'


def clean_text(text: str) -> str:
    """Remove newlines and carriage returns from text for signature"""
    if not text:
        return ""
    return re.sub(r'[\n\r]', '', str(text))


def generate_payment_signature(params: Dict[str, Any]) -> str:
    """
    Generate P_SIGN signature for JUSAN payment creation API
    SHA512 of: SHARED_SECRET + ORDER;AMOUNT;CURRENCY;MERCHANT;TERMINAL;NONCE;CLIENT_ID;DESC;DESC_ORDER;EMAIL;BACKREF;...

    Based on documentation page 20
    """
    # Build signature string with parameters in correct order
    sign_parts = [
        JUSAN_SHARED_SECRET,
        str(params.get('ORDER', '')),
        str(params.get('AMOUNT', '')),
        str(params.get('CURRENCY', '')),
        str(params.get('MERCHANT', '')),
        str(params.get('TERMINAL', '')),
        str(params.get('NONCE', '')),
        str(params.get('CLIENT_ID', '')),
        clean_text(params.get('DESC', '')),
        clean_text(params.get('DESC_ORDER', '')),
        str(params.get('EMAIL', '')),
        str(params.get('BACKREF', '')),
        str(params.get('Ucaf_Flag', '')),
        str(params.get('Ucaf_Authentication_Data', '')),
        str(params.get('RECUR_FREQ', '')),
        str(params.get('RECUR_EXP', '')),
        str(params.get('INT_REF', '')),
        str(params.get('RECUR_REF', '')),
        str(params.get('PAYMENT_TO', '')),
        str(params.get('MK_TOKEN', '')),
        str(params.get('MERCH_TOKEN_ID', '')),
        str(params.get('MERCH_PAYTO_TOKEN_ID', '')),
    ]

    # First part is secret, rest are joined with semicolons
    sign_string = sign_parts[0] + ';'.join(sign_parts[1:]) + ';'

    # Generate SHA512
    signature = hashlib.sha512(sign_string.encode('utf-8')).hexdigest()

    return signature


def generate_callback_signature(params: Dict[str, Any]) -> str:
    """
    Generate signature for verifying callback/webhook from JUSAN
    Based on callback parameters: order, mpi_order, rrn, res_code, amount, currency, res_desc
    """
    sign_parts = [
        JUSAN_SHARED_SECRET,
        str(params.get('order', '')),
        str(params.get('mpi_order', '')),
        str(params.get('rrn', '')),
        str(params.get('res_code', '')),
        str(params.get('amount', '')),
        str(params.get('currency', '')),
        str(params.get('res_desc', '')),
    ]

    sign_string = sign_parts[0] + ';'.join(sign_parts[1:]) + ';'
    signature = hashlib.sha512(sign_string.encode('utf-8')).hexdigest()

    return signature


def create_payment_url(
    order_id: str,
    amount: float,
    currency: str = "KZT",
    description: str = "VPN TEA Subscription",
    client_id: Optional[str] = None,
    email: Optional[str] = None,
    backref: Optional[str] = None,
    language: str = "ru"
) -> Dict[str, Any]:
    """
    Create payment URL for redirect to JUSAN payment page

    Args:
        order_id: Unique order identifier (6-22 chars)
        amount: Payment amount with dot separator
        currency: ISO 4217 currency code (KZT, USD, etc.)
        description: Short description (1-50 chars)
        client_id: Optional client identifier
        email: Optional client email
        backref: URL for payment result redirect
        language: Page language (ru/en)

    Returns dict with:
    - payment_url: URL to redirect user
    - order_id: Order ID for tracking
    """

    # Format amount with dot separator
    amount_str = f"{amount:.2f}"

    # Generate nonce
    nonce = datetime.now().strftime('%Y%m%d%H%M%S') + order_id[:8]

    params = {
        'MERCHANT': JUSAN_MERCHANT,
        'TERMINAL': JUSAN_TERMINAL,
        'ORDER': order_id[:22],  # Max 22 chars
        'AMOUNT': amount_str,
        'CURRENCY': currency,
        'DESC': description[:50],  # Max 50 chars
        'LANGUAGE': language,
        'NONCE': nonce,
    }

    if client_id:
        params['CLIENT_ID'] = client_id

    if email:
        params['EMAIL'] = email

    if backref:
        params['BACKREF'] = backref

    # Generate signature
    params['P_SIGN'] = generate_payment_signature(params)

    # Build payment URL
    payment_url = f"{JUSAN_PAYMENT_URL}?{urlencode(params)}"

    logger.info(f"Created JUSAN payment URL for order {order_id}, amount {amount_str} {currency}")

    return {
        'payment_url': payment_url,
        'order_id': order_id,
        'params': params
    }


def generate_status_signature(params: Dict[str, Any]) -> str:
    """Generate signature for status check API"""
    sign_parts = [
        JUSAN_SHARED_SECRET,
        str(params.get('MERCHANT', '')),
        str(params.get('ORDER', '')),
    ]
    sign_string = sign_parts[0] + ';'.join(sign_parts[1:]) + ';'
    return hashlib.sha512(sign_string.encode('utf-8')).hexdigest()


async def check_payment_status(order_id: str) -> Dict[str, Any]:
    """
    Check payment status via JUSAN API

    Returns:
    - status: 'pending', 'paid', 'failed', 'cancelled'
    - details: Full response from API
    """

    params = {
        'MERCHANT': JUSAN_MERCHANT,
        'ORDER': order_id,
        'GETSTATUS': '1',
    }

    params['P_SIGN'] = generate_status_signature(params)

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                JUSAN_API_URL,
                data=params,
                timeout=30
            )

            response_text = response.text
            logger.info(f"JUSAN status response for {order_id}: {response_text[:500]}")

            # Parse status based on response
            # Status codes: N=New, S=Success, E=Error, R=Reversal OK, etc.
            if 'status="S"' in response_text or '<status>S</status>' in response_text:
                return {'status': 'paid', 'details': response_text}
            elif 'status="N"' in response_text or 'status="W"' in response_text:
                return {'status': 'pending', 'details': response_text}
            elif 'status="R"' in response_text:
                return {'status': 'cancelled', 'details': response_text}
            else:
                return {'status': 'failed', 'details': response_text}

    except Exception as e:
        logger.error(f"JUSAN status check error: {e}")
        return {'status': 'error', 'details': str(e)}


async def cancel_payment(order_id: str, amount: float, reason: str = "User request") -> Dict[str, Any]:
    """
    Cancel/refund payment
    """

    params = {
        'MERCHANT': JUSAN_MERCHANT,
        'ORDER': order_id,
        'REV_AMOUNT': f"{amount:.2f}",
        'REV_DESC': reason[:50],
    }

    # Generate cancellation signature
    sign_parts = [
        JUSAN_SHARED_SECRET,
        params['MERCHANT'],
        params['ORDER'],
        params['REV_AMOUNT'],
        clean_text(params['REV_DESC']),
    ]
    params['P_SIGN'] = hashlib.sha512((sign_parts[0] + ';'.join(sign_parts[1:]) + ';').encode()).hexdigest()

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                JUSAN_API_URL,
                data=params,
                timeout=30
            )

            response_text = response.text
            logger.info(f"JUSAN cancel response: {response_text[:500]}")

            # Check result code
            if 'res_code="0"' in response_text or '<res_code>0</res_code>' in response_text:
                return {'success': True, 'details': response_text}
            else:
                return {'success': False, 'details': response_text}

    except Exception as e:
        logger.error(f"JUSAN cancel error: {e}")
        return {'success': False, 'error': str(e)}


def verify_callback_signature(params: Dict[str, Any]) -> bool:
    """
    Verify signature from JUSAN callback/webhook

    Callback params include: order, mpi_order, rrn, res_code, amount, currency, res_desc, sign
    """
    received_sign = params.get('sign', '').lower()

    if not received_sign:
        logger.warning("No signature in callback")
        return False

    calculated_sign = generate_callback_signature(params).lower()

    is_valid = received_sign == calculated_sign

    if not is_valid:
        logger.warning(f"Callback signature mismatch: received={received_sign[:20]}..., calculated={calculated_sign[:20]}...")

    return is_valid


def parse_callback(params: Dict[str, Any]) -> Dict[str, Any]:
    """
    Parse payment callback from JUSAN

    Callback params:
    - order: Order ID
    - mpi_order: MPI order number
    - rrn: Retrieval reference number (on success)
    - res_code: Result code (0 = success)
    - amount: Operation amount
    - currency: Operation currency
    - res_desc: Result description
    - sign: Signature
    """

    order_id = params.get('order', '')
    res_code = params.get('res_code', '')
    rrn = params.get('rrn', '')

    # Verify signature
    is_valid = verify_callback_signature(params)

    if not is_valid:
        logger.warning(f"Invalid callback signature for order {order_id}")
        return {
            'valid': False,
            'order_id': order_id,
            'status': 'invalid_signature'
        }

    # Determine payment status based on res_code
    # 0 = success, 9 = cancelled, others = error
    if res_code == '0':
        status = 'paid'
    elif res_code == '9':
        status = 'cancelled'
    else:
        status = 'failed'

    return {
        'valid': True,
        'order_id': order_id,
        'status': status,
        'res_code': res_code,
        'rrn': rrn,
        'amount': params.get('amount', ''),
        'currency': params.get('currency', ''),
        'description': params.get('res_desc', '')
    }


# Mock payment for testing when JUSAN credentials not configured
class MockPayment:
    """Mock payment processor for development/testing"""

    @staticmethod
    def create_payment_url(order_id: str, amount: float, **kwargs) -> Dict[str, Any]:
        backref = kwargs.get('backref', '')
        return {
            'payment_url': f'{backref}?order={order_id}&mock=true',
            'order_id': order_id,
            'mock': True
        }

    @staticmethod
    async def check_status(order_id: str) -> Dict[str, Any]:
        return {
            'status': 'paid',
            'mock': True
        }


# ==================== CARD TOKENIZATION ====================

def create_tokenization_url(
    order_id: str,
    amount: float,
    currency: str = "KZT",
    description: str = "VPN TEA - Сохранение карты",
    client_id: Optional[str] = None,
    email: Optional[str] = None,
    backref: Optional[str] = None,
    language: str = "ru"
) -> Dict[str, Any]:
    """
    Create payment URL with card tokenization (MK_TOKEN)
    The card will be saved for future automatic payments

    Uses MK_TOKEN=1 parameter to request token generation
    """

    amount_str = f"{amount:.2f}"
    nonce = datetime.now().strftime('%Y%m%d%H%M%S') + order_id[:8]

    params = {
        'MERCHANT': JUSAN_MERCHANT,
        'TERMINAL': JUSAN_TERMINAL,
        'ORDER': order_id[:22],
        'AMOUNT': amount_str,
        'CURRENCY': currency,
        'DESC': description[:50],
        'LANGUAGE': language,
        'NONCE': nonce,
        'MK_TOKEN': '1',  # Request token generation
    }

    if client_id:
        params['CLIENT_ID'] = client_id

    if email:
        params['EMAIL'] = email

    if backref:
        params['BACKREF'] = backref

    params['P_SIGN'] = generate_payment_signature(params)

    payment_url = f"{JUSAN_PAYMENT_URL}?{urlencode(params)}"

    logger.info(f"Created JUSAN tokenization URL for order {order_id}")

    return {
        'payment_url': payment_url,
        'order_id': order_id,
        'params': params,
        'tokenization': True
    }


def create_token_payment_url(
    order_id: str,
    amount: float,
    token_id: str,
    currency: str = "KZT",
    description: str = "VPN TEA - Автооплата",
    client_id: Optional[str] = None,
    backref: Optional[str] = None,
    language: str = "ru"
) -> Dict[str, Any]:
    """
    Create payment using saved card token (MERCH_TOKEN_ID)
    For automatic payments and balance top-up
    """

    amount_str = f"{amount:.2f}"
    nonce = datetime.now().strftime('%Y%m%d%H%M%S') + order_id[:8]

    params = {
        'MERCHANT': JUSAN_MERCHANT,
        'TERMINAL': JUSAN_TERMINAL,
        'ORDER': order_id[:22],
        'AMOUNT': amount_str,
        'CURRENCY': currency,
        'DESC': description[:50],
        'LANGUAGE': language,
        'NONCE': nonce,
        'MERCH_TOKEN_ID': token_id,  # Use saved card token
    }

    if client_id:
        params['CLIENT_ID'] = client_id

    if backref:
        params['BACKREF'] = backref

    params['P_SIGN'] = generate_payment_signature(params)

    payment_url = f"{JUSAN_PAYMENT_URL}?{urlencode(params)}"

    logger.info(f"Created token payment URL for order {order_id}, token {token_id[:8]}...")

    return {
        'payment_url': payment_url,
        'order_id': order_id,
        'params': params,
        'token_payment': True
    }


async def charge_saved_card(
    order_id: str,
    amount: float,
    token_id: str,
    currency: str = "KZT",
    description: str = "VPN TEA - Автооплата"
) -> Dict[str, Any]:
    """
    Directly charge a saved card without redirect
    Server-to-server payment using card token

    Returns:
    - success: bool
    - status: 'paid', 'failed', 'pending'
    - rrn: Reference number if successful
    """

    amount_str = f"{amount:.2f}"
    nonce = datetime.now().strftime('%Y%m%d%H%M%S') + order_id[:8]

    params = {
        'MERCHANT': JUSAN_MERCHANT,
        'TERMINAL': JUSAN_TERMINAL,
        'ORDER': order_id[:22],
        'AMOUNT': amount_str,
        'CURRENCY': currency,
        'DESC': description[:50],
        'NONCE': nonce,
        'MERCH_TOKEN_ID': token_id,
        'TRTYPE': '1',  # Purchase transaction type
    }

    params['P_SIGN'] = generate_payment_signature(params)

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                JUSAN_API_URL,
                data=params,
                timeout=60
            )

            response_text = response.text
            logger.info(f"Token charge response for {order_id}: {response_text[:500]}")

            # Parse response
            if 'res_code="0"' in response_text or '<res_code>0</res_code>' in response_text:
                # Extract RRN if present
                rrn = ""
                if 'rrn="' in response_text:
                    start = response_text.find('rrn="') + 5
                    end = response_text.find('"', start)
                    rrn = response_text[start:end]

                return {
                    'success': True,
                    'status': 'paid',
                    'rrn': rrn,
                    'details': response_text
                }
            else:
                return {
                    'success': False,
                    'status': 'failed',
                    'details': response_text
                }

    except Exception as e:
        logger.error(f"Token charge error: {e}")
        return {
            'success': False,
            'status': 'error',
            'error': str(e)
        }


def parse_tokenization_callback(params: Dict[str, Any]) -> Dict[str, Any]:
    """
    Parse tokenization callback to extract card token

    Additional callback params for tokenization:
    - token_id: The card token for future payments
    - card_mask: Masked card number (e.g., 4***1234)
    - card_expiry: Card expiry date
    """

    base_result = parse_callback(params)

    if base_result.get('status') == 'paid' and base_result.get('valid'):
        # Extract token info if present
        token_id = params.get('token_id', '') or params.get('merch_token_id', '')
        card_mask = params.get('card_mask', '') or params.get('pan', '')
        card_expiry = params.get('card_expiry', '') or params.get('exp_date', '')

        if token_id:
            base_result['token_id'] = token_id
            base_result['card_mask'] = card_mask
            base_result['card_expiry'] = card_expiry
            base_result['tokenization_success'] = True
            logger.info(f"Card tokenized: {card_mask}, token: {token_id[:8]}...")
        else:
            base_result['tokenization_success'] = False

    return base_result


def is_configured() -> bool:
    """Check if JUSAN credentials are configured"""
    return bool(JUSAN_MERCHANT and JUSAN_TERMINAL and JUSAN_SHARED_SECRET)


def get_payment_processor():
    """Get appropriate payment processor based on configuration"""
    if is_configured():
        logger.info("Using JUSAN payment processor")
        return {
            'create_payment_url': create_payment_url,
            'check_status': check_payment_status,
            'cancel': cancel_payment,
            'verify_callback': verify_callback_signature,
            'parse_callback': parse_callback,
            'is_mock': False
        }
    else:
        logger.warning("JUSAN credentials not configured, using mock payment")
        return {
            'create_payment_url': MockPayment.create_payment_url,
            'check_status': MockPayment.check_status,
            'is_mock': True
        }
