from django import template

register = template.Library()


@register.simple_tag
def dict_get(mapping, *keys):
    """Look up mapping[key] (single key) or mapping[(key1, key2)] (tuple key)."""
    key = keys[0] if len(keys) == 1 else tuple(keys)
    try:
        return mapping.get(key, '')
    except AttributeError:
        return ''
