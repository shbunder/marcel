# The browser Marcel looks at web pages with. Built and started by compose.yml, as service "browser".
#
# Playwright's own image, which holds Chromium, and its server. The version is the one marcel-kit[browser] asks for:
# both move together.
FROM mcr.microsoft.com/playwright/python:v1.66.1-noble

RUN pip install --no-cache-dir --break-system-packages playwright==1.66.1

USER pwuser
EXPOSE 3000

CMD ["python3", "-m", "playwright", "run-server", "--host", "0.0.0.0", "--port", "3000"]
