FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/scraper \
    SOCCERDATA_DIR=/scraper/cache/soccerdata

WORKDIR /scraper

# Keep the optional scraper stack out of the web app runtime image.
COPY scraper/requirements.txt ./scraper/requirements.txt
RUN pip install --no-cache-dir -r scraper/requirements.txt \
    && python -c "import pathlib, soccerdata as sd; sd.ESPN(data_dir=pathlib.Path('/tmp/soccerdata'))" \
    && rm -rf /tmp/soccerdata

# app/data.py is reused only for canonical team names from the existing history.
COPY app/ ./app/
COPY scraper/ ./scraper/

RUN mkdir -p /scraper/SCRAPED-DATA /scraper/cache/soccerdata

ENTRYPOINT ["python", "-m", "scraper.soccerdata_scraper"]
CMD ["--source", "espn", "--output", "/scraper/SCRAPED-DATA/enriched_matches.csv"]
