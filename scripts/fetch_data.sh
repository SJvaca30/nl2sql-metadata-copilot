#!/usr/bin/env bash
# AdventureWorksDW 원본 CSV(MIT, microsoft/sql-server-samples)를 data/raw/awdw 에 받는다.
set -euo pipefail
cd "$(dirname "$0")/.."
B=https://raw.githubusercontent.com/microsoft/sql-server-samples/master/samples/databases/adventure-works/data-warehouse-install-script
mkdir -p data/raw/awdw
for f in instawdbdw.sql DimCurrency.csv DimCustomer.csv DimDate.csv DimGeography.csv DimProduct.csv \
         DimProductCategory.csv DimProductSubcategory.csv DimPromotion.csv DimReseller.csv \
         DimSalesTerritory.csv FactInternetSales.csv FactResellerSales.csv; do
  [ -s "data/raw/awdw/$f" ] || curl -fsSL -o "data/raw/awdw/$f" "$B/$f"
done
curl -fsSL -o data/raw/awdw/LICENSE-sql-server-samples.txt https://raw.githubusercontent.com/microsoft/sql-server-samples/master/license.txt
echo "ok: data/raw/awdw"
