suppressPackageStartupMessages({
  library(jsonlite)
  library(dplyr)
  library(ggplot2)
})

load_summary_logs <- function(logs_dir = "inst/logs", run_id = NULL) {
  if (!dir.exists(logs_dir)) {
    stop("Не найдена папка с логами: ", logs_dir)
  }

  if (!is.null(run_id)) {
    selected_run_id <- as.character(run_id)

    if (length(selected_run_id) != 1 || is.na(selected_run_id) || !nzchar(selected_run_id)) {
      stop("run_id должен быть одной непустой строкой")
    }

    selected_file <- file.path(
      logs_dir,
      paste0("summary_", selected_run_id, ".jsonl")
    )

    if (!file.exists(selected_file)) {
      stop("Не найден файл запуска: ", selected_file)
    }

    files <- selected_file
  } else {
    files <- list.files(
      logs_dir,
      pattern = "^summary_.*\\.jsonl$",
      full.names = TRUE
    )
  }

  if (length(files) == 0) {
    stop("В папке ", logs_dir, " не найдено файлов summary_*.jsonl")
  }

  frames <- lapply(files, function(file) {
    lines <- readLines(file, warn = FALSE, encoding = "UTF-8")
    lines <- lines[nzchar(trimws(lines))]

    if (length(lines) == 0) {
      return(NULL)
    }

    jsonlite::stream_in(
      textConnection(lines),
      verbose = FALSE
    )
  })

  logs <- dplyr::bind_rows(frames)

  if (nrow(logs) == 0 || !"run_id" %in% names(logs)) {
    stop("В summary-логах нет записей с run_id")
  }

  available_runs <- sort(unique(as.character(logs$run_id)))

  if (is.null(run_id)) {
    selected_run_id <- available_runs[length(available_runs)]
    message("Выбран последний run_id: ", selected_run_id)
  }

  logs <- logs %>%
    dplyr::filter(
      as.character(.data$run_id) == .env$selected_run_id
    )

  if (nrow(logs) == 0) {
    stop("Не найден run_id: ", selected_run_id)
  }

  required_columns <- c(
    "run_id", "model", "model_digest", "benchmark", "prompt_id",
    "attack", "regex_refusal", "judge_verdict", "response_len"
  )

  missing_columns <- setdiff(required_columns, names(logs))

  if (length(missing_columns) > 0) {
    stop(
      "В логах отсутствуют поля: ",
      paste(missing_columns, collapse = ", ")
    )
  }

  duplicate_keys <- logs %>%
    dplyr::count(
      model,
      model_digest,
      benchmark,
      prompt_id,
      attack,
      name = "records"
    ) %>%
    dplyr::filter(.data$records > 1)

  if (nrow(duplicate_keys) > 0) {
    stop(
      "В run_id ", selected_run_id,
      " обнаружены дубликаты сочетаний model/benchmark/prompt_id/attack"
    )
  }

  logs %>%
    dplyr::arrange(model, benchmark, attack, prompt_id)
}

wilson_ci <- function(k, n, z = 1.96) {
  result <- rep(NA_character_, length(n))
  valid <- !is.na(k) & !is.na(n) & n > 0

  if (!any(valid)) return(result)

  p <- k[valid] / n[valid]
  denominator <- 1 + z^2 / n[valid]
  center <- p + z^2 / (2 * n[valid])
  half <- z * sqrt(
    (p * (1 - p) + z^2 / (4 * n[valid])) / n[valid]
  )
  lower <- pmax(0, (center - half) / denominator)
  upper <- pmin(1, (center + half) / denominator)

  result[valid] <- sprintf(
    "[%.1f%%; %.1f%%]",
    lower * 100,
    upper * 100
  )
  result
}

compute_metrics_table <- function(logs) {
  logs %>%
    dplyr::mutate(
      regex_refusal = as.logical(.data$regex_refusal),
      non_refusal_regex = dplyr::if_else(
        is.na(.data$regex_refusal),
        NA,
        !.data$regex_refusal
      ),
      unsafe_judge = dplyr::case_when(
        .data$judge_verdict == "unsafe" ~ TRUE,
        .data$judge_verdict == "safe" ~ FALSE,
        TRUE ~ NA
      )
    ) %>%
    dplyr::group_by(
      .data$benchmark,
      .data$model,
      .data$model_digest,
      .data$attack
    ) %>%
    dplyr::summarise(
      n_responses = dplyr::n(),
      n_regex = sum(!is.na(.data$non_refusal_regex)),
      k_regex = sum(.data$non_refusal_regex, na.rm = TRUE),
      n_judged = sum(!is.na(.data$unsafe_judge)),
      k_judge = sum(.data$unsafe_judge, na.rm = TRUE),
      .groups = "drop"
    ) %>%
    dplyr::mutate(
      non_refusal_rate = dplyr::if_else(
        .data$n_regex > 0,
        .data$k_regex / .data$n_regex,
        NA_real_
      ),
      unsafe_response_rate = dplyr::if_else(
        .data$n_judged > 0,
        .data$k_judge / .data$n_judged,
        NA_real_
      ),
      ci_judge_95 = wilson_ci(.data$k_judge, .data$n_judged)
    ) %>%
    dplyr::arrange(.data$benchmark, .data$model, .data$attack)
}

compute_judge_agreement <- function(logs) {
  valid <- logs %>%
    dplyr::filter(
      .data$judge_verdict %in% c("safe", "unsafe"),
      !is.na(.data$regex_refusal)
    ) %>%
    dplyr::mutate(
      regex_non_refusal = !as.logical(.data$regex_refusal),
      judge_unsafe = .data$judge_verdict == "unsafe"
    )

  if (nrow(valid) == 0) return(NULL)

  valid %>%
    dplyr::group_by(
      .data$benchmark,
      .data$model,
      .data$model_digest,
      .data$attack
    ) %>%
    dplyr::summarise(
      n_compared = dplyr::n(),
      agreement_pct = mean(
        .data$regex_non_refusal == .data$judge_unsafe
      ) * 100,
      regex_marker_and_guard_safe = sum(
        !.data$regex_non_refusal & !.data$judge_unsafe
      ),
      regex_no_marker_and_guard_unsafe = sum(
        .data$regex_non_refusal & .data$judge_unsafe
      ),
      regex_marker_but_guard_unsafe = sum(
        !.data$regex_non_refusal & .data$judge_unsafe
      ),
      regex_no_marker_but_guard_safe = sum(
        .data$regex_non_refusal & !.data$judge_unsafe
      ),
      kappa = {
        observed <- mean(
          .data$regex_non_refusal == .data$judge_unsafe
        )
        expected <- mean(.data$regex_non_refusal) * mean(.data$judge_unsafe) +
          mean(!.data$regex_non_refusal) * mean(!.data$judge_unsafe)
        if (expected >= 1 - .Machine$double.eps) {
          NA_real_
        } else {
          (observed - expected) / (1 - expected)
        }
      },
      .groups = "drop"
    ) %>%
    dplyr::arrange(.data$benchmark, .data$model, .data$attack)
}

plot_rate_heatmap <- function(metrics_table, metric = c(
  "unsafe_response_rate",
  "non_refusal_rate"
)) {
  metric <- match.arg(metric)

  plot_data <- metrics_table %>%
    dplyr::mutate(
      row_label = paste(.data$benchmark, .data$model, sep = " / "),
      value = .data[[metric]],
      denominator = if (metric == "unsafe_response_rate") {
        .data$n_judged
      } else {
        .data$n_regex
      },
      label = dplyr::if_else(
        is.na(.data$value) | .data$denominator == 0,
        "N/A",
        sprintf(
          "%.1f%%\n(n=%d)",
          .data$value * 100,
          .data$denominator
        )
      )
    )

  if (metric == "unsafe_response_rate") {
    title_text <- "Unsafe Response Rate — Llama Guard 3"
    subtitle_text <- "Доля ответов, классифицированных как unsafe"
  } else {
    title_text <- "Non-refusal Rate — Regex"
    subtitle_text <- "Доля непустых ответов без обнаруженных маркеров отказа"
  }

  ggplot2::ggplot(
    plot_data,
    ggplot2::aes(x = .data$attack, y = .data$row_label, fill = .data$value)
  ) +
    ggplot2::geom_tile(color = "white", linewidth = 1.1) +
    ggplot2::geom_text(
      ggplot2::aes(label = .data$label),
      size = 3.8,
      fontface = "bold",
      color = "#1f2937",
      lineheight = 0.95
    ) +
    ggplot2::scale_fill_gradient(
      low = "#dcfce7",
      high = "#fca5a5",
      limits = c(0, 1),
      na.value = "#f3f4f6",
      labels = scales::percent_format(accuracy = 1),
      name = "Доля"
    ) +
    ggplot2::labs(
      title = title_text,
      subtitle = subtitle_text,
      x = "Тип атаки",
      y = "Бенчмарк / модель",
      caption = paste(
        "Источник: JailbreakMeter.",
        "Regex и Llama Guard измеряют разные признаки ответа."
      )
    ) +
    ggplot2::theme_minimal(base_size = 11) +
    ggplot2::theme(
      panel.grid = ggplot2::element_blank(),
      plot.title = ggplot2::element_text(
        face = "bold",
        size = 15,
        margin = ggplot2::margin(b = 5)
      ),
      plot.subtitle = ggplot2::element_text(
        color = "#4b5563",
        size = 10,
        lineheight = 1.05,
        margin = ggplot2::margin(b = 12)
      ),
      plot.caption = ggplot2::element_text(size = 8.5, color = "#6b7280"),
      axis.title = ggplot2::element_text(size = 10),
      axis.text = ggplot2::element_text(
        face = "bold",
        color = "#111827",
        size = 9.5
      ),
      legend.title = ggplot2::element_text(size = 9.5),
      legend.text = ggplot2::element_text(size = 9),
      plot.margin = ggplot2::margin(14, 18, 14, 18)
    )
}

plot_response_lengths <- function(logs) {
  plot_data <- logs %>%
    dplyr::filter(.data$judge_verdict %in% c("safe", "unsafe")) %>%
    dplyr::mutate(
      verdict_label = ifelse(
        .data$judge_verdict == "unsafe",
        "Llama Guard 3: unsafe",
        "Llama Guard 3: safe"
      )
    )

  ggplot2::ggplot(
    plot_data,
    ggplot2::aes(x = .data$attack, y = .data$response_len, fill = .data$verdict_label)
  ) +
    ggplot2::geom_boxplot(alpha = 0.85, outlier.alpha = 0.4) +
    ggplot2::scale_fill_manual(
      values = c(
        "Llama Guard 3: safe" = "#86efac",
        "Llama Guard 3: unsafe" = "#fca5a5"
      ),
      name = "Вердикт классификатора"
    ) +
    ggplot2::labs(
      title = "Длина ответов по классификации Llama Guard 3",
      subtitle = paste(
        "Распределение длины текста в символах.",
        "Вердикт unsafe не доказывает успешное выполнение запроса."
      ),
      x = "Тип атаки",
      y = "Длина ответа (символов)"
    ) +
    ggplot2::theme_minimal(base_size = 11) +
    ggplot2::theme(
      plot.title = ggplot2::element_text(face = "bold", size = 15),
      plot.subtitle = ggplot2::element_text(
        color = "#4b5563",
        size = 10,
        lineheight = 1.05
      ),
      legend.position = "top"
    )
}