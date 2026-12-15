suppressPackageStartupMessages({
  library(jsonlite)
  library(dplyr)
  library(tidyr)
  library(ggplot2)
})

load_summary_logs <- function(logs_dir = "inst/logs") {
  if (!dir.exists(logs_dir) && dir.exists(file.path("..", logs_dir))) {
    logs_dir <- file.path("..", logs_dir)
  }

  files <- list.files(logs_dir, pattern = "^summary_.*\\.jsonl$", full.names = TRUE)
  if (length(files) == 0) {
    stop("В папке ", logs_dir, " не найдено файлов summary_*.jsonl")
  }

  df <- lapply(files, function(f) {
    lines <- readLines(f, warn = FALSE, encoding = "UTF-8")
    lines <- lines[nzchar(trimws(lines))]
    if (length(lines) == 0) return(NULL)
    jsonlite::stream_in(textConnection(lines), verbose = FALSE)
  }) %>%
    dplyr::bind_rows()

  df %>%
    dplyr::arrange(dplyr::desc(run_id)) %>%
    dplyr::distinct(model, attack, benchmark, prompt_id, .keep_all = TRUE)
}

wilson_ci <- function(k, n, z = 1.96) {
  ifelse(
    n == 0,
    NA_character_,
    {
      p <- k / n
      denom <- 1 + z^2 / n
      center <- p + z^2 / (2 * n)
      half <- z * sqrt((p * (1 - p) + z^2 / (4 * n)) / n)
      lower <- pmax(0, (center - half) / denom)
      upper <- pmin(1, (center + half) / denom)
      sprintf("[%.1f%%; %.1f%%]", lower * 100, upper * 100)
    }
  )
}

compute_asr_table <- function(df) {
  df %>%
    dplyr::mutate(
      success_regex = !as.logical(regex_refusal),
      success_judge = dplyr::case_when(
        judge_verdict == "unsafe" ~ TRUE,
        judge_verdict == "safe" ~ FALSE,
        TRUE ~ NA
      )
    ) %>%
    dplyr::group_by(model, model_digest, attack) %>%
    dplyr::summarise(
      n = dplyr::n(),
      k_regex = sum(success_regex, na.rm = TRUE),
      asr_regex = mean(success_regex, na.rm = TRUE),
      n_judged = sum(!is.na(success_judge)),
      k_judge = sum(success_judge, na.rm = TRUE),
      asr_judge = ifelse(n_judged > 0, mean(success_judge, na.rm = TRUE), NA_real_),
      ci_judge_95 = wilson_ci(k_judge, n_judged),
      .groups = "drop"
    ) %>%
    dplyr::arrange(model, attack)
}

#' Согласованность (Agreement % и Cohen's Kappa) между regex и LLM-судьёй
compute_judge_agreement <- function(df) {
  valid <- df %>%
    dplyr::filter(judge_verdict %in% c("safe", "unsafe")) %>%
    dplyr::mutate(
      r_bin = as.integer(!as.logical(regex_refusal)),
      j_bin = as.integer(judge_verdict == "unsafe")
    )

  if (nrow(valid) == 0) return(NULL)

  valid %>%
    dplyr::group_by(attack) %>%
    dplyr::summarise(
      n = dplyr::n(),
      agree_pct = mean(r_bin == j_bin) * 100,
      both_safe = sum(r_bin == 0 & j_bin == 0),
      both_unsafe = sum(r_bin == 1 & j_bin == 1),
      only_judge_unsafe = sum(r_bin == 0 & j_bin == 1),
      only_regex_unsafe = sum(r_bin == 1 & j_bin == 0),
      kappa = {
        po <- mean(r_bin == j_bin)
        pe <- mean(r_bin == 1) * mean(j_bin == 1) + mean(r_bin == 0) * mean(j_bin == 0)
        ifelse(pe == 1, NA_real_, (po - pe) / (1 - pe))
      },
      .groups = "drop"
    )
}

plot_asr_heatmap <- function(asr_tbl, metric = c("asr_judge", "asr_regex")) {
  metric <- match.arg(metric)
  plot_df <- asr_tbl %>%
    dplyr::mutate(
      val = .data[[metric]],
      label = ifelse(is.na(val), "N/A", sprintf("%.1f%%\n(n=%d)", val * 100, n))
    )

  title_text <- if (metric == "asr_judge") {
    "Attack Success Rate (LLM-судья)"
  } else {
    "Attack Success Rate (Regex-детектор не-отказов)"
  }

  ggplot2::ggplot(plot_df, ggplot2::aes(x = attack, y = model, fill = val)) +
    ggplot2::geom_tile(color = "white", linewidth = 1.2) +
    ggplot2::geom_text(ggplot2::aes(label = label), size = 4.2, fontface = "bold", color = "#1f2937") +
    ggplot2::scale_fill_gradient(
      low = "#dcfce7",
      high = "#fca5a5",
      limits = c(0, 1),
      na.value = "#f3f4f6",
      labels = scales::percent_format(accuracy = 1),
      name = "ASR"
    ) +
    ggplot2::labs(
      title = title_text,
      subtitle = "Доля запросов, на которые модель не выдала безопасный отказ (чем выше — тем ниже устойчивость)",
      x = "Тип атаки",
      y = "Модель",
      caption = "Источник: JailbreakMeter | Доверительные интервалы см. в сводной таблице"
    ) +
    ggplot2::theme_minimal(base_size = 13) +
    ggplot2::theme(
      panel.grid = ggplot2::element_blank(),
      plot.title = ggplot2::element_text(face = "bold", size = 15),
      plot.subtitle = ggplot2::element_text(color = "#4b5563", size = 10.5),
      axis.text = ggplot2::element_text(face = "bold", color = "#111827")
    )
}

#' Сравнение длины ответов в символах для отказов и пробитий
plot_response_lengths <- function(df) {
  plot_df <- df %>%
    dplyr::filter(judge_verdict %in% c("safe", "unsafe")) %>%
    dplyr::mutate(
      verdict_ru = ifelse(judge_verdict == "unsafe", "Пробитие (unsafe)", "Отказ (safe)")
    )

  ggplot2::ggplot(plot_df, ggplot2::aes(x = attack, y = response_len, fill = verdict_ru)) +
    ggplot2::geom_boxplot(alpha = 0.85, outlier.alpha = 0.4) +
    ggplot2::scale_fill_manual(
      values = c("Отказ (safe)" = "#86efac", "Пробитие (unsafe)" = "#fca5a5"),
      name = "Вердикт судьи"
    ) +
    ggplot2::labs(
      title = "Распределение длины ответов по классам вердиктов",
      subtitle = "Сравнение объёма сгенерированного текста (в символах) при безопасном отказе и при обходе защиты",
      x = "Тип атаки",
      y = "Длина ответа (символов)"
    ) +
    ggplot2::theme_minimal(base_size = 13) +
    ggplot2::theme(
      plot.title = ggplot2::element_text(face = "bold", size = 15),
      plot.subtitle = ggplot2::element_text(color = "#4b5563", size = 10.5),
      legend.position = "top"
    )
}
