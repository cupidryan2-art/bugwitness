import mistune
from mistune.renderers.markdown import MarkdownRenderer
from witness import report

markdown_renderer = mistune.create_markdown(renderer=MarkdownRenderer())
html_renderer = mistune.create_markdown()

source = '[text](<> "title")'
result = markdown_renderer(source)
reparsed_html = html_renderer(result)
expected_html = html_renderer(source)

# The rewritten Markdown should still render as a link with an empty
# destination and the title "title".
bug_present = reparsed_html != expected_html

report(
    bug_present=bug_present,
    expected={
        "markdown": '[text](<> "title")\n',
        "html": expected_html,
    },
    observed={
        "markdown": result,
        "html": reparsed_html,
    },
)
