#####################################################################
# Script_name: web_scraper.py
#
# Objective:
# This script scrapes drug catalog information from multiple HTML
# pages, extracts and cleans drug attributes using BeautifulSoup,
# exports the normalized records into a CSV backup, and loads the
# processed records into a PostgreSQL staging table.
#
# Created by: Abhijith Shibu
#
# Created on: 20-12-2026
#####################################################################


# Pseudo Code:
#
# 1. Read database, scraping, and file path settings from the
#    configuration file.
# 2. Configure console and file logging.
# 3. Establish a database connection and execute the SQL
#    initialization file to verify table presence.
# 4. Read the configured HTML page filenames and fetch HTML
#    content from local files or through HTTP requests.
# 5. Parse HTML content using BeautifulSoup and identify
#    all div.drug-card containers.
# 6. Extract, clean, and normalize drug attributes, handling
#    missing manufacturer information using UNKNOWN.
# 7. Store the extracted records in a pandas DataFrame and
#    remove duplicate records based on sku_code.
# 8. Export the normalized dataset into a CSV backup file.
# 9. Truncate the staging table and load the latest records
#    using a database transaction.
# 10. Log the processing summary and close the database engine.


# ===============================================================
# PART A: CONFIGURATION AND DATABASE SETUP
# ===============================================================


# ---------------------------------------------------------------
# A1. Import Required Libraries
# ---------------------------------------------------------------

import configparser
import logging
import re
import sys

from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

from bs4 import BeautifulSoup
from sqlalchemy import create_engine, text


# ---------------------------------------------------------------
# A2. Define Project Paths
# ---------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent

CONFIG_FILE = BASE_DIR / "config" / "settings.ini"


# ---------------------------------------------------------------
# A3. Load Configuration Settings
# ---------------------------------------------------------------

config = configparser.ConfigParser()

if not CONFIG_FILE.exists():
    raise FileNotFoundError(
        f"Configuration file not found: {CONFIG_FILE}"
    )

config.read(CONFIG_FILE)


# Database configuration

DB_HOST = config.get("database", "host")
DB_PORT = config.get("database", "port")
DB_NAME = config.get("database", "dbname")
DB_USER = config.get("database", "user")
DB_PASSWORD = config.get("database", "password")


# Scraping configuration

BASE_URL = config.get("scraping", "base_url")

USE_LOCAL_FILES = config.getboolean(
    "scraping",
    "use_local_files"
)

LOCAL_HTML_DIR = BASE_DIR / config.get(
    "scraping",
    "local_html_dir"
)

PAGE_FILES = [
    filename.strip()
    for filename in config.get(
        "scraping",
        "page_files"
    ).split(",")
    if filename.strip()
]

REQUEST_TIMEOUT = config.getint(
    "scraping",
    "request_timeout_sec"
)


# File path configuration

SQL_FILE = BASE_DIR / config.get(
    "paths",
    "sql_init_file"
)

OUTPUT_DIR = BASE_DIR / config.get(
    "paths",
    "output_csv"
)

LOG_FILE = BASE_DIR / config.get(
    "paths",
    "log_file"
)


# ---------------------------------------------------------------
# A4. Configure Logging
# ---------------------------------------------------------------

# Create the log directory if it does not exist.

LOG_FILE.parent.mkdir(
    parents=True,
    exist_ok=True
)


# Configure logging to console and log file.

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            LOG_FILE,
            encoding="utf-8"
        )
    ],
    force=True
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------
# A5. Establish Database Connection
# ---------------------------------------------------------------

DATABASE_URL = (
    f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}"
    f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

engine = create_engine(DATABASE_URL)


# ---------------------------------------------------------------
# A6. Execute SQL Initialization File
# ---------------------------------------------------------------

def initialize_database():

    # Verify that the SQL initialization file exists.

    if not SQL_FILE.exists():
        raise FileNotFoundError(
            f"SQL initialization file not found: {SQL_FILE}"
        )

    # Read the SQL initialization query.

    with open(
        SQL_FILE,
        "r",
        encoding="utf-8"
    ) as file:

        sql_query = file.read()

    # Execute the SQL query.

    with engine.begin() as conn:

        conn.execute(text(sql_query))

    logger.info(
        "Database schema setup completed successfully."
    )


# ===============================================================
# PART B: WEB SCRAPING AND HTML RETRIEVAL
# ===============================================================


# ---------------------------------------------------------------
# B1. Fetch HTML Content
# ---------------------------------------------------------------

def fetch_html(filename):

    if USE_LOCAL_FILES:

        # Read HTML directly from the local directory.

        html_file = LOCAL_HTML_DIR / filename

        logger.info(
            "Reading local HTML file: %s",
            filename
        )

        with open(
            html_file,
            "r",
            encoding="utf-8"
        ) as file:

            return file.read()

    else:

        # Retrieve HTML through an HTTP request.

        url = f"{BASE_URL.rstrip('/')}/{filename}"

        logger.info(
            "Fetching HTML through HTTP: %s",
            url
        )

        try:

            response = requests.get(
                url,
                timeout=REQUEST_TIMEOUT
            )

            response.raise_for_status()

            return response.text

        except requests.RequestException:

            logger.exception(
                "HTTP retrieval failed for %s",
                filename
            )

            raise


# ===============================================================
# PART C: HTML PARSING AND DATA EXTRACTION
# ===============================================================


# ---------------------------------------------------------------
# C1. Extract and Normalize Drug Information
# ---------------------------------------------------------------

def parse_drug_page(html_content, filename):

    # Parse HTML content.

    soup = BeautifulSoup(
        html_content,
        "html.parser"
    )

    # Find all drug card containers.

    drug_cards = soup.select("div.drug-card")

    records = []

    for card in drug_cards:

        # Extract SKU and normalize to uppercase.

        sku_code = (
            card.get("data-sku") or ""
        ).strip().upper()

        # Extract drug name.

        drug_name_tag = card.find(
            "h2",
            class_="drug-name"
        )

        drug_name = (
            drug_name_tag.get_text(strip=True)
            if drug_name_tag else ""
        )

        # Extract therapeutic area.

        therapeutic_tag = card.find(
            "span",
            class_="therapeutic-area"
        )

        therapeutic_area = (
            therapeutic_tag.get_text(strip=True)
            if therapeutic_tag else ""
        )

        # Extract dosage form.

        dosage_tag = card.find(
            "span",
            class_="dosage-form"
        )

        dosage_form = (
            dosage_tag.get_text(strip=True)
            if dosage_tag else ""
        )

        # Extract and clean unit price.

        price_tag = card.find(
            "span",
            class_="unit-price"
        )

        raw_price = (
            price_tag.get_text(strip=True)
            if price_tag else ""
        )

        cleaned_price = re.sub(
            r"[^0-9.]",
            "",
            raw_price
        )

        unit_price_usd = (
            round(float(cleaned_price), 2)
            if cleaned_price else 0.00
        )

        # Extract cold-chain storage condition.

        storage_tag = card.find(
            "span",
            class_="storage-tag"
        )

        storage_text = (
            storage_tag.get_text(strip=True)
            if storage_tag else ""
        )

        requires_cold_chain = (
            "cold-chain" in storage_text.lower()
        )

        # Extract stock status.

        stock_tag = card.find(
            "span",
            class_="stock-status"
        )

        stock_status = (
            stock_tag.get_text(strip=True).upper()
            if stock_tag else ""
        )

        # Extract manufacturer with defensive fallback.

        manufacturer_tag = card.find(
            "span",
            class_="manufacturer"
        )

        manufacturer = (
            manufacturer_tag.get_text(strip=True)
            if manufacturer_tag
            and manufacturer_tag.get_text(strip=True)
            else "UNKNOWN"
        )

        # Store the extracted drug information.

        record = {
            "sku_code": sku_code,
            "drug_name": drug_name,
            "therapeutic_area": therapeutic_area,
            "dosage_form": dosage_form,
            "unit_price_usd": unit_price_usd,
            "requires_cold_chain": requires_cold_chain,
            "stock_status": stock_status,
            "manufacturer": manufacturer,
            "source_page": filename
        }

        records.append(record)

    logger.info(
        "Parsed %d drug records from %s",
        len(records),
        filename
    )

    return records


# ===============================================================
# PART D: DATA PROCESSING AND DATABASE LOADING
# ===============================================================


# ---------------------------------------------------------------
# D1. Main Processing Function
# ---------------------------------------------------------------

def main():

    start_time = datetime.now()

    try:

        # STEP 1: Initialize the ingestion process.

        logger.info(
            "scrape_pharma_catalog.py started at %s",
            start_time.strftime("%d/%m/%Y %H:%M:%S")
        )

        logger.info(
            "STEP 1: Initializing web scraping ingestion process."
        )

        logger.info(
            "STEP 1 completed successfully."
        )


        # STEP 2: Load configuration settings.

        logger.info(
            "STEP 2: Loading configuration and scraping settings."
        )

        logger.info(
            "STEP 2 completed successfully."
        )


        # STEP 3: Configure database connection.

        logger.info(
            "STEP 3: Configuring logging and database connection."
        )

        with engine.connect():

            logger.info(
                "Database connection established successfully."
            )

        logger.info(
            "STEP 3 completed successfully."
        )


        # STEP 4: Initialize database table.

        logger.info(
            "STEP 4: Initializing database table."
        )

        initialize_database()

        logger.info(
            "STEP 4 completed successfully."
        )


        # STEP 5: Read configured HTML pages.

        logger.info(
            "STEP 5: Reading HTML drug catalog pages."
        )

        html_pages = []

        for filename in PAGE_FILES:

            html_content = fetch_html(filename)

            html_pages.append(
                (html_content, filename)
            )

        total_pages = len(html_pages)

        logger.info(
            "Total HTML pages fetched: %d",
            total_pages
        )

        logger.info(
            "STEP 5 completed successfully."
        )


        # STEP 6: Extract and process drug information.

        logger.info(
            "STEP 6: Extracting and processing drug catalog details."
        )

        all_records = []

        for html_content, filename in html_pages:

            page_records = parse_drug_page(
                html_content,
                filename
            )

            all_records.extend(page_records)

        logger.info(
            "HTML data extraction and processing completed."
        )

        logger.info(
            "STEP 6 completed successfully."
        )


        # STEP 7: Remove duplicate drug records.

        logger.info(
            "STEP 7: Removing duplicate drug records."
        )

        # Convert extracted records into a DataFrame.

        df = pd.DataFrame(
            all_records,
            columns=[
                "sku_code",
                "drug_name",
                "therapeutic_area",
                "dosage_form",
                "unit_price_usd",
                "requires_cold_chain",
                "stock_status",
                "manufacturer",
                "source_page"
            ]
        )

        # Remove duplicate records based on SKU.

        initial_record_count = len(df)

        df = df.drop_duplicates(
            subset=["sku_code"],
            keep="first"
        )

        duplicate_count = initial_record_count - len(df)

        logger.info(
            "Duplicate records removed: %d",
            duplicate_count
        )

        logger.info(
            "Duplicate removal completed successfully."
        )

        logger.info(
            "STEP 7 completed successfully."
        )


        # STEP 8: Export CSV backup.

        logger.info(
            "STEP 8: Exporting processed records to CSV."
        )

        # Create output directory if it does not exist.

        OUTPUT_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        csv_file = OUTPUT_DIR / "scraped_drug_catalog.csv"

        # Export the processed DataFrame.

        df.to_csv(
            csv_file,
            index=False
        )

        logger.info(
            "Scraped catalog exported to CSV successfully: %s",
            csv_file
        )

        logger.info(
            "STEP 8 completed successfully."
        )


        # STEP 9: Load records into PostgreSQL.

        logger.info(
            "STEP 9: Loading processed records into database."
        )

        with engine.begin() as conn:

            # Remove previously loaded records.

            conn.execute(
                text(
                    "TRUNCATE TABLE stg_scraped_drug_catalog"
                )
            )

            # Load the latest normalized records.

            if not df.empty:

                df.to_sql(
                    "stg_scraped_drug_catalog",
                    con=conn,
                    if_exists="append",
                    index=False
                )

        logger.info(
            "Database persistence completed successfully."
        )

        logger.info(
            "Records loaded into stg_scraped_drug_catalog: %d",
            len(df)
        )

        logger.info(
            "STEP 9 completed successfully."
        )


        # STEP 10: Record processing results.

        logger.info(
            "STEP 10: Recording web scraping processing results."
        )

        total_records = len(df)

        cold_chain_count = int(
            df["requires_cold_chain"].sum()
        )

        ambient_count = (
            total_records - cold_chain_count
        )

        logger.info(
            "Total HTML pages parsed: %d",
            total_pages
        )

        logger.info(
            "Total drug records processed: %d",
            total_records
        )

        logger.info(
            "Total cold-chain drug records: %d",
            cold_chain_count
        )

        logger.info(
            "Total ambient drug records: %d",
            ambient_count
        )

        logger.info(
            "STEP 10 completed successfully."
        )

        end_time = datetime.now()

        logger.info(
            "scrape_pharma_catalog.py completed at %s",
            end_time.strftime("%d/%m/%Y %H:%M:%S")
        )


    except Exception:

        logger.exception(
            "Web scraping ingestion process failed."
        )

        raise


    finally:

        # Close the database engine.

        engine.dispose()

        logger.info(
            "Database engine disposed."
        )


# ---------------------------------------------------------------
# D2. Script Entry Point
# ---------------------------------------------------------------

if __name__ == "__main__":

    main()
