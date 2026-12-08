"""Report sections follow saved accounting periods, without a calendar engine."""


def fiscal_sections(rows, filters, current):
    start = (filters['fiscalYear'], filters['fiscalPeriod'])
    end = (filters.get('fiscalYearEnd', start[0]), filters.get('fiscalPeriodEnd', start[1]))
    if start == end:
        return []
    # Keep empty endpoints so an explicitly requested inactive period still has
    # its opening/closing. Intermediate sections come from actual saved facts.
    periods = set(rows.filter(current).order_by().values_list('fiscal_year', 'fiscal_period').distinct())
    periods.update((start, end))
    return [{**filters, 'fiscalYear': year, 'fiscalPeriod': period,
             'fiscalYearEnd': year, 'fiscalPeriodEnd': period}
            for year, period in sorted(periods)]
