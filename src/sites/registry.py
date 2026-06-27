from .tripadvisor import CONFIG as TRIPADVISOR_CONFIG


SITE_CONFIGS = {
    TRIPADVISOR_CONFIG.name: TRIPADVISOR_CONFIG,
}


def get_site_config(site_name):
    try:
        return SITE_CONFIGS[site_name]
    except KeyError as exc:
        available = ", ".join(sorted(SITE_CONFIGS))
        raise ValueError(f"Unknown site '{site_name}'. Available sites: {available}") from exc
