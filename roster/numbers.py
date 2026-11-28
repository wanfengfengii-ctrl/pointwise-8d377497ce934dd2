from operations.contract import require_text


class DisplayNumber(str):
    def __new__(cls, value):
        return super().__new__(cls, require_text(value, 'display_number'))


def format_runner_label(runner_id, display_number):
    return f'{display_number} ({runner_id})'
