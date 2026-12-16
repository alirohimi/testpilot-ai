"""Simulated fixture planner and deterministic, non-executed script artifacts."""


def propose_booking():
    """Return a fixed demo proposal. The supplied brief is not interpreted."""
    def journey(name, steps):
        return {'name': name, 'safe_retry': False, 'steps': steps}
    page = {'action': 'open', 'value': '/booking'}
    return {'journeys': [
        journey('Open booking', [page.copy(), {'action': 'verify', 'value': 'Studio booking'}]),
        journey('Enter name', [page.copy(), {'action': 'fill', 'target': 'Name', 'value': 'Synthetic user'}, {'action': 'verify', 'value': 'Name entered'}]),
        journey('Submit booking', [page.copy(), {'action': 'fill', 'target': 'Name', 'value': 'Synthetic user'}, {'action': 'click', 'target': 'Book'}, {'action': 'verify', 'value': 'Booking confirmed'}]),
    ]}


def compile_scripts(suite):
    """Generate deterministic review artifacts from already validated steps.

    These scripts require the controlled fixture route and are never executed.
    The fixture runner interprets the same approved structured plan instead.
    """
    scripts = []
    for index, journey in enumerate(suite['journeys'], 1):
        lines = ['from playwright.sync_api import expect', '', 'def test_journey(page):']
        for step in journey['steps']:
            action = step['action']
            if action == 'open':
                lines.append("    page.goto(" + repr('https://demo.invalid' + step['value']) + ")")
            elif action == 'fill':
                lines.append('    page.get_by_label(' + repr(step['target']) + ', exact=True).fill(' + repr(step['value']) + ')')
            elif action == 'click':
                lines.append('    page.get_by_role("button", name=' + repr(step['target']) + ', exact=True).click()')
            elif action == 'verify':
                lines.append('    expect(page.get_by_text(' + repr(step['value']) + ', exact=True)).to_be_visible()')
            else:
                raise ValueError('Unsupported action')
        scripts.append({'name': 'journey_' + str(index) + '.py', 'content': '\n'.join(lines) + '\n'})
    return scripts
