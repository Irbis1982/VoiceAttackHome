use pyo3::prelude::*;
use pyo3::types::PyDict;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread;
use std::time::Duration;

// Глобальный флаг для остановки мониторинга
static RUNNING: AtomicBool = AtomicBool::new(false);

/// Запускает мониторинг активных окон (вызывается из Python)
#[pyfunction]
fn start_window_monitor(callback: PyObject) -> PyResult<()> {
    if RUNNING.load(Ordering::Relaxed) {
        return Err(PyErr::new::<pyo3::exceptions::PyRuntimeError, _>(
            "Мониторинг уже запущен"
        ));
    }
    
    RUNNING.store(true, Ordering::Relaxed);
    
    thread::spawn(move || {
        let mut last_active_window = String::new();
        
        while RUNNING.load(Ordering::Relaxed) {
            // Здесь будет код получения активного окна через Windows API
            // Пока используем заглушку
            thread::sleep(Duration::from_millis(100));
        }
    });
    
    Ok(())
}

/// Останавливает мониторинг
#[pyfunction]
fn stop_window_monitor() -> PyResult<()> {
    RUNNING.store(false, Ordering::Relaxed);
    Ok(())
}

/// Экспортируем функции в Python
#[pymodule]
fn rust_bridge(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(cosine_similarity, m)?)?;
    m.add_function(wrap_pyfunction!(euclidean_distance, m)?)?;
    m.add_function(wrap_pyfunction!(start_window_monitor, m)?)?;
    m.add_function(wrap_pyfunction!(stop_window_monitor, m)?)?;
    Ok(())
}