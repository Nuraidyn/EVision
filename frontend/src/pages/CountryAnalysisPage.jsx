import React, { useCallback, useContext, useMemo, useState } from "react";

import { fetchObservationsWithMeta } from "../api/analyticsApi";
import { seriesSummary } from "../api/assistantApi";
import AskAssistantPanel from "../components/assistant/AskAssistantPanel";
import ChoroplethMap from "../components/ChoroplethMap";
import ComparisonDashboard from "../components/ComparisonDashboard";
import CountryMultiSelect from "../components/CountryMultiSelect";
import IndicatorMultiSelect from "../components/IndicatorMultiSelect";
import PresetDrawer from "../components/PresetDrawer";
import WorkspaceActionBar from "../components/WorkspaceActionBar";
import AIInsightPreview from "../components/landing/AIInsightPreview";
import AnalyticsPreview from "../components/landing/AnalyticsPreview";
import { useAnalysis } from "../context/AnalysisContext";
import { useAssistantPageContext } from "../context/AssistantContext";
import AuthContext from "../context/AuthContext";
import { useI18n } from "../context/I18nContext";
import { useUI } from "../context/UIContext";
import { MAX_COUNTRIES, MAX_INDICATORS } from "../constants";

export default function CountryAnalysisPage() {
  const { t } = useI18n();
  const { user } = useContext(AuthContext);
  const { openAuthModal } = useUI();
  const {
    countries,
    indicators,
    catalogStatus,
    selectedCountries,
    setSelectedCountries,
    selectedIndicators,
    setSelectedIndicators,
    chartType,
    setChartType,
    startYear,
    setStartYear,
    endYear,
    setEndYear,
    minAnalysisYear,
    maxAnalysisYear,
  } = useAnalysis();

  const [datasets, setDatasets] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectionWarning, setSelectionWarning] = useState("");
  const [presetDrawerOpen, setPresetDrawerOpen] = useState(false);
  const [suggestedPresetName, setSuggestedPresetName] = useState("");
  const [viewMode, setViewMode] = useState("expanded");

  const chartTypes = useMemo(
    () => [
      { value: "line", label: t("home.chartLine") },
      { value: "bar", label: t("home.chartBar") },
      { value: "scatter", label: t("home.chartScatter") },
    ],
    [t]
  );

  const correlationPair = useMemo(() => {
    if (selectedIndicators.length >= 2) {
      return [selectedIndicators[0], selectedIndicators[1]];
    }
    return [];
  }, [selectedIndicators]);

  /* What the assistant sees: the selection and a compact summary of each loaded series. */
  const indicatorLabel = useCallback(
    (code) => {
      const ind = indicators.find((i) => i.code === code);
      return ind ? ind.label || ind.name || code : code;
    },
    [indicators]
  );
  useAssistantPageContext({
    title: t("assistant.route./compare"),
    summary: selectedCountries.length ? `${selectedCountries.join(", ")} · ${startYear}–${endYear}` : "",
    state: {
      page: "compare",
      signed_in: Boolean(user),
      selected_countries: selectedCountries,
      selected_indicators: selectedIndicators.map(indicatorLabel),
      years: [startYear, endYear],
      chart_type: chartType,
      comparison_loaded: datasets.length > 0,
      series: datasets.map((d) => ({
        indicator: indicatorLabel(d.indicator),
        by_country: Object.fromEntries(d.series.map((s) => [s.country, seriesSummary(s.data)])),
      })),
      series_format: "n points; first/last/min/max as [year, value]",
    },
  });

  const yearOptions = useMemo(() => {
    const options = [];
    for (let year = maxAnalysisYear; year >= minAnalysisYear; year -= 1) {
      options.push(year);
    }
    return options;
  }, [minAnalysisYear, maxAnalysisYear]);

  const runComparison = useCallback(async () => {
    if (!user) {
      openAuthModal();
      return;
    }
    if (!selectedCountries.length || !selectedIndicators.length) {
      setError(t("home.errorSelectMin"));
      return;
    }
    if (selectedCountries.length > MAX_COUNTRIES || selectedIndicators.length > MAX_INDICATORS) {
      setError(t("home.errorTooManySelection", { countries: MAX_COUNTRIES, indicators: MAX_INDICATORS }));
      return;
    }
    if (startYear > endYear) {
      setError(t("home.errorStartEnd"));
      return;
    }
    if (startYear < minAnalysisYear || endYear > maxAnalysisYear) {
      setError(t("home.errorYearRange", { min: minAnalysisYear, max: maxAnalysisYear }));
      return;
    }
    setError("");
    setSelectionWarning("");
    setIsLoading(true);
    try {
      const data = await Promise.all(
        selectedIndicators.map(async (indicator) => {
          const series = await Promise.all(
            selectedCountries.map(async (country) => {
              const payload = await fetchObservationsWithMeta({
                country,
                indicator,
                start_year: startYear,
                end_year: endYear,
              });
              return { country, data: payload.data, meta: payload.meta };
            })
          );
          return { indicator, series };
        })
      );
      setDatasets(data);
      const hasEmpty = data.some((entry) => entry.series.some((s) => s.meta?.empty));
      if (hasEmpty) {
        setSelectionWarning(t("home.warningNoData"));
      }

      // Auto-generate preset name suggestion
      const indLabels = selectedIndicators
        .slice(0, 2)
        .map((code) => {
          const ind = indicators.find((i) => i.code === code);
          return ind ? (ind.label || ind.name || code) : code;
        })
        .join(", ");
      const countryLabels = selectedCountries.slice(0, 3).join(", ");
      const extra = selectedIndicators.length > 2 ? ` +${selectedIndicators.length - 2}` : "";
      setSuggestedPresetName(`${indLabels}${extra} · ${countryLabels} (${startYear}–${endYear})`);
    } catch (err) {
      const status = err?.response?.status;
      if (status === 401) {
        openAuthModal();
      } else if (status === 403) {
        setError(t("compare.agreementRequired"));
      } else {
        setError(t("home.errorLoad"));
      }
    } finally {
      setIsLoading(false);
    }
  }, [user, openAuthModal, selectedCountries, selectedIndicators, startYear, endYear, minAnalysisYear, maxAnalysisYear, t]);

  return (
    <>
      <WorkspaceActionBar onOpenDrawer={() => setPresetDrawerOpen(true)} />

      <AnalyticsPreview>
        <section className="panel">
          <h3 className="panel-title">{t("home.controlsTitle")}</h3>
          <div className="grid md:grid-cols-2 gap-6 mt-4">
            <CountryMultiSelect
              countries={countries}
              selected={selectedCountries}
              maxSelection={MAX_COUNTRIES}
              onSelect={(next) => {
                setSelectionWarning("");
                setSelectedCountries(next);
              }}
              onLimitReached={setSelectionWarning}
            />
            <IndicatorMultiSelect
              indicators={indicators}
              selected={selectedIndicators}
              maxSelection={MAX_INDICATORS}
              onChange={(next) => {
                setSelectionWarning("");
                setSelectedIndicators(next);
              }}
              onLimitReached={setSelectionWarning}
            />
          </div>
          <div className="grid md:grid-cols-3 gap-4 mt-6">
            <div>
              <label className="label">{t("home.chartType")}</label>
              <select
                className="input"
                value={chartType}
                onChange={(e) => setChartType(e.target.value)}
              >
                {chartTypes.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">{t("home.startYear")}</label>
              <select
                className="input"
                value={startYear}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setStartYear(v);
                  if (v > endYear) setEndYear(v);
                }}
              >
                {yearOptions.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">{t("home.endYear")}</label>
              <select
                className="input"
                value={endYear}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setEndYear(v);
                  if (v < startYear) setStartYear(v);
                }}
              >
                {yearOptions.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <p className="text-[11px] text-muted mt-2">
            {t("home.availableYearRange", { min: minAnalysisYear, max: maxAnalysisYear })}
          </p>
          <div className="flex flex-wrap items-center justify-between gap-3 mt-6">
            <div className="flex items-center gap-2">
              <button
                className="btn-primary"
                type="button"
                onClick={runComparison}
                disabled={isLoading}
                aria-busy={isLoading}
              >
                {isLoading ? t("home.loading") : t("home.runComparison")}
              </button>

              {/* View toggle — shown only when charts are rendered */}
              {datasets.length > 1 && (
                <div className="flex gap-1">
                  <button
                    type="button"
                    title={t("comparison.viewExpanded")}
                    onClick={() => setViewMode("expanded")}
                    className={`tab flex items-center gap-1.5 px-3 py-1.5 text-sm ${viewMode === "expanded" ? "tab-active" : ""}`}
                  >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <rect x="3" y="3" width="18" height="18" rx="2" /><line x1="3" y1="9" x2="21" y2="9" />
                    </svg>
                    <span className="hidden sm:inline">{t("comparison.viewExpanded")}</span>
                  </button>
                  <button
                    type="button"
                    title={t("comparison.viewGrid")}
                    onClick={() => setViewMode("grid")}
                    className={`tab flex items-center gap-1.5 px-3 py-1.5 text-sm ${viewMode === "grid" ? "tab-active" : ""}`}
                  >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <rect x="3" y="3" width="8" height="8" rx="1" /><rect x="13" y="3" width="8" height="8" rx="1" />
                      <rect x="3" y="13" width="8" height="8" rx="1" /><rect x="13" y="13" width="8" height="8" rx="1" />
                    </svg>
                    <span className="hidden sm:inline">{t("comparison.viewGrid")}</span>
                  </button>
                </div>
              )}
            </div>

            <div className="text-xs text-muted">
              {t("home.countSummary", {
                countries: selectedCountries.length,
                indicators: selectedIndicators.length,
              })}
            </div>
          </div>
          {!user && (
            <p className="text-xs text-muted mt-3">
              {t("compare.loginRequired")}{" "}
              <button
                type="button"
                className="underline hover:text-accent transition-colors"
                onClick={openAuthModal}
              >
                {t("auth.signIn")}
              </button>
            </p>
          )}
          {(catalogStatus.error || error) && (
            <p className="text-xs text-rose-200/90 mt-3" role="alert">
              {catalogStatus.error || error}
            </p>
          )}
          {selectionWarning && (
            <p className="text-xs text-amber-700/90 dark:text-amber-200/90 mt-2" role="status">
              {selectionWarning}
            </p>
          )}
        </section>

        <ComparisonDashboard
          datasets={datasets}
          chartType={chartType}
          correlationPair={correlationPair}
          indicators={indicators}
          isLoading={isLoading}
          viewMode={viewMode}
        />
      </AnalyticsPreview>

      <div className="section-divider" aria-hidden="true" />

      <AIInsightPreview>
        <AskAssistantPanel
          hasData={datasets.length > 0}
          questions={[t("assistant.suggest./compare.1"), t("assistant.suggest./compare.2")]}
        />
      </AIInsightPreview>

      <div className="section-divider" aria-hidden="true" />

      <ChoroplethMap />

      <PresetDrawer
        isOpen={presetDrawerOpen}
        onClose={() => setPresetDrawerOpen(false)}
        suggestedName={suggestedPresetName}
      />
    </>
  );
}
