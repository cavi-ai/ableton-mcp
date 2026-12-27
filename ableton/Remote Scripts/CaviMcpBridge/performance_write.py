"""Dispatch handlers for performance write."""

def handle_get_instrument_comparison_adoption_source(song, method, params, state_version, application=None, fingerprint=None):
    if method in ("get_instrument_comparison_adoption_source", "adopt_instrument_comparison",
                  "get_instrument_comparison_source", "prepare_instrument_comparison",
                  "get_instrument_comparison", "select_instrument_comparison"):
        try:
            from . import instrument_comparison
        except ImportError:
            import instrument_comparison
        handlers = {"get_instrument_comparison_source": instrument_comparison.read_source,
                    "get_instrument_comparison_adoption_source": instrument_comparison.read_adoption_source,
                    "adopt_instrument_comparison": instrument_comparison.adopt,
                    "prepare_instrument_comparison": instrument_comparison.prepare,
                    "get_instrument_comparison": instrument_comparison.read_comparison,
                    "select_instrument_comparison": instrument_comparison.select}
        return handlers[method](song, params, state_version)

# Bridge dispatch for this domain.
def dispatch(song, request, method, params, state_version, application, fingerprint):
    return handle_get_instrument_comparison_adoption_source(song, method, params, state_version, application, fingerprint)
