"""Check the original Continue sequence for each automated public result."""
import re


def result_routes(log, mode):
    """Accept a direct End or the complete two-screen local XP flow."""
    prefix = f'Public result Continue routed: mode={mode} source=remote next='
    routes = []
    for row in re.finditer(re.escape(prefix) + r'(\S+)', log):
        route = row.group(1)
        if route == 'QuestProgress':
            tail = re.split(r'Client world released:|Public native return:|Public result Continue routed:',
                            log[row.end():], maxsplit=1)[0]
            pages = re.findall(r'Battle Pass native Continue: page=(\d+) \(automated\)', tail)
            if pages != ['1', '2'] or 'Battle Pass native page unavailable' in tail:
                raise AssertionError('missing or out-of-order native Warpath Continue')
        elif route != 'End':
            raise AssertionError('unexpected public result route')
        routes.append(row.group())
    return routes


def single_result_route(log, mode):
    routes = result_routes(log, mode)
    if len(routes) != 1:
        raise AssertionError('expected one public result Continue')
    return routes[0]
