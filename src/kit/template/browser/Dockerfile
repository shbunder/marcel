# The browser Marcel looks at web pages with. Built and started by compose.yml, as service "browser".
#
# Playwright's own image, which holds Chromium, and its server. The version is the one marcel-kit[browser] asks for:
# both move together.
#
# "--unsafe" lets the family's service, the only one that reaches this server, start Chromium with an option of its own:
# which key to trust. That is the gate's, which opens and reads all that the browser sends (see compose.yml).
FROM mcr.microsoft.com/playwright/python:v1.66.1-noble

RUN pip install --no-cache-dir --break-system-packages playwright==1.66.1

USER pwuser
EXPOSE 3000

CMD ["python3", "-m", "playwright", "run-server", "--host", "0.0.0.0", "--port", "3000", "--unsafe"]
