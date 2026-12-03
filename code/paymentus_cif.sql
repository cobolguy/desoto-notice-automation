-- Read-only Munis data for comparison with the Tyler CIF.
SET NOCOUNT ON;
SET LOCK_TIMEOUT 10000;

SELECT b.AccountIdentifier, b.CustomerNumber, b.CustomerDeliveryAddressId,
       b.Installment1DueDate, b.BillId, b.BillYear, b.BillNumber,
       b.BillAmountTOTAL, b.UnpaidBalanceTOTAL, b.DueNowAmountTOTAL,
       b.PastDueAmountTOTAL
INTO #Bills
FROM AccountsReceivableReportingServices.BillBalances b
WHERE b.BillCategory = 60;

WITH Ranked AS (
    SELECT b.*,
           ROW_NUMBER() OVER (
               PARTITION BY b.AccountIdentifier, b.CustomerNumber
               ORDER BY b.Installment1DueDate DESC, b.BillYear DESC,
                        b.BillNumber DESC, b.BillId DESC
           ) AS Latest,
           SUM(b.UnpaidBalanceTOTAL) OVER (PARTITION BY b.AccountIdentifier, b.CustomerNumber) AS NetBalance,
           SUM(b.DueNowAmountTOTAL) OVER (PARTITION BY b.AccountIdentifier, b.CustomerNumber) AS DueNow,
           SUM(b.PastDueAmountTOTAL) OVER (PARTITION BY b.AccountIdentifier, b.CustomerNumber) AS PastDue,
           FIRST_VALUE(b.UnpaidBalanceTOTAL) OVER (
               PARTITION BY b.AccountIdentifier, b.CustomerNumber
               ORDER BY CASE WHEN b.UnpaidBalanceTOTAL > 0 THEN 0 ELSE 1 END,
                        b.Installment1DueDate DESC, b.BillYear DESC, b.BillNumber DESC, b.BillId DESC
           ) AS LatestOpenNet,
           FIRST_VALUE(b.Installment1DueDate) OVER (
               PARTITION BY b.AccountIdentifier, b.CustomerNumber
               ORDER BY CASE WHEN b.UnpaidBalanceTOTAL > 0 THEN 0 ELSE 1 END,
                        b.Installment1DueDate DESC, b.BillYear DESC, b.BillNumber DESC, b.BillId DESC
           ) AS LatestOpenDueDate,
           SUM(CASE WHEN b.UnpaidBalanceTOTAL < 0 THEN b.UnpaidBalanceTOTAL ELSE 0 END)
               OVER (PARTITION BY b.AccountIdentifier, b.CustomerNumber) AS Credits
    FROM #Bills b
)
SELECT b.*, c.PrimaryName, a.Line1, a.Line2, a.City, a.State, a.ZipCode,
       e.Address AS Email, p.Number AS Phone,
       n.[Full] AS FullName, n.[First] AS FirstName, n.[Last] AS LastName,
       n.[Middle] AS MiddleName,
       u.am_street_number AS StreetNumber, u.am_location_suffix AS NumberSuffix,
       u.am_loc_pre_dir AS PreDirection, u.am_location_street AS Street,
       u.am_loc_street_type AS StreetType, u.am_loc_post_dir AS PostDirection,
       u.am_loc_unit_type AS UnitType, u.am_location_unit AS UnitNumber,
       u.am_location_city AS ServiceCity, u.am_loc_state AS ServiceState,
       u.am_loc_zip_code AS ServiceZip
INTO #Cif
FROM Ranked b
LEFT JOIN AccountsReceivableReportingServices.Customers c
  ON c.CustomerDeliveryAddressId = b.CustomerDeliveryAddressId
 AND c.CustomerNumber = b.CustomerNumber
LEFT JOIN AccountsReceivable.CustomerDeliveryAddresses d ON d.Id = b.CustomerDeliveryAddressId
LEFT JOIN AccountsReceivable.CustomerAddresses a ON a.Id = c.CustomerAddressId
LEFT JOIN AccountsReceivable.CustomerEmailAddresses e ON e.Id = d.CustomerEmailAddressId
LEFT JOIN AccountsReceivable.CustomerPhoneNumbers p ON p.Id = d.CustomerPhoneNumberId
LEFT JOIN AccountsReceivable.CustomerNames n ON n.Id = d.CustomerName1Id
LEFT JOIN dbo.ut_account_master u ON u.a_account = b.AccountIdentifier
WHERE b.Latest = 1;

SELECT (SELECT REPLACE(RTRIM(b.AccountIdentifier), '-', '') AS Account,
               b.CustomerNumber AS CustomerId,
               CONVERT(char(10), b.Installment1DueDate, 23) AS DueDate,
               b.BillAmountTOTAL AS LatestBilled, b.UnpaidBalanceTOTAL AS LatestNet,
               b.LatestOpenNet, CONVERT(char(10), b.LatestOpenDueDate, 23) AS LatestOpenDueDate,
               b.NetBalance, b.DueNow, b.PastDue, b.Credits,
               b.PrimaryName, b.Line1, b.Line2, b.City, b.State, b.ZipCode,
               b.Email, b.Phone, b.FullName, b.FirstName, b.LastName, b.MiddleName,
               b.StreetNumber, b.NumberSuffix, b.PreDirection, b.Street,
               b.StreetType, b.PostDirection, b.UnitType, b.UnitNumber,
               b.ServiceCity, b.ServiceState, b.ServiceZip
        FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)
FROM #Cif b
ORDER BY b.AccountIdentifier, b.CustomerNumber;

SELECT CONCAT('{"row_count":', COUNT_BIG(*), '}') FROM #Cif;
