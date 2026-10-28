"""
RKN (Roskomnadzor) blocked domains service
Fetches real blocked domains from antifilter.download
"""

import aiohttp
import logging
from datetime import datetime, timezone
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

# Sources for blocked domains
RKN_SOURCES = {
    'antifilter_domains': 'https://antifilter.download/list/domains.lst',
    'antifilter_allyouneed': 'https://antifilter.download/list/allyouneed.lst',
}


async def fetch_blocked_domains(source: str = 'antifilter_domains', limit: int = 1000) -> Dict:
    """
    Fetch blocked domains from antifilter.download
    """
    url = RKN_SOURCES.get(source, RKN_SOURCES['antifilter_domains'])

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=30) as response:
                if response.status != 200:
                    logger.error(f'Failed to fetch RKN list: HTTP {response.status}')
                    return {'success': False, 'error': f'HTTP {response.status}'}

                content = await response.text()

        # Parse domains
        lines = content.strip().split('\n')
        domains = []

        for line in lines[:limit]:
            domain = line.strip()
            if domain and not domain.startswith('#'):
                domains.append({
                    'domain': domain,
                    'reason': 'Реестр Роскомнадзора',
                    'source': source,
                    'added_at': datetime.now(timezone.utc).isoformat()
                })

        return {
            'success': True,
            'domains': domains,
            'total_in_source': len(lines),
            'fetched': len(domains),
            'source_url': url
        }

    except Exception as e:
        logger.error(f'Error fetching RKN list: {e}')
        return {'success': False, 'error': str(e)}


async def import_domains_to_db(db, domains: List[Dict], batch_size: int = 100) -> Dict:
    """
    Import domains to database in batches
    """
    imported = 0
    updated = 0
    errors = 0

    for i in range(0, len(domains), batch_size):
        batch = domains[i:i + batch_size]

        for domain_data in batch:
            try:
                result = await db.rkn_blocked_domains.update_one(
                    {'domain': domain_data['domain']},
                    {'$set': domain_data},
                    upsert=True
                )

                if result.upserted_id:
                    imported += 1
                elif result.modified_count:
                    updated += 1

            except Exception as e:
                logger.error(f'Error importing domain {domain_data.get("domain")}: {e}')
                errors += 1

    return {
        'imported': imported,
        'updated': updated,
        'errors': errors,
        'total': len(domains)
    }
