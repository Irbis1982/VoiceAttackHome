use pyo3::prelude::*;

/// Вычисляет косинусное сходство между двумя векторами (для голосовой биометрии)
#[pyfunction]
fn cosine_similarity(vec_a: Vec<f32>, vec_b: Vec<f32>) -> PyResult<f32> {
    if vec_a.len() != vec_b.len() {
        return Err(PyErr::new::<pyo3::exceptions::PyValueError, _>(
            "Векторы должны быть одинаковой длины"
        ));
    }
    
    let dot_product: f32 = vec_a.iter().zip(vec_b.iter()).map(|(a, b)| a * b).sum();
    let norm_a: f32 = vec_a.iter().map(|x| x * x).sum::<f32>().sqrt();
    let norm_b: f32 = vec_b.iter().map(|x| x * x).sum::<f32>().sqrt();
    
    if norm_a == 0.0 || norm_b == 0.0 {
        return Ok(0.0);
    }
    
    Ok(dot_product / (norm_a * norm_b))
}

/// Вычисляет евклидово расстояние между двумя векторами (для распознавания лиц)
#[pyfunction]
fn euclidean_distance(vec_a: Vec<f32>, vec_b: Vec<f32>) -> PyResult<f32> {
    if vec_a.len() != vec_b.len() {
        return Err(PyErr::new::<pyo3::exceptions::PyValueError, _>(
            "Векторы должны быть одинаковой длины"
        ));
    }
    
    let sum: f32 = vec_a.iter().zip(vec_b.iter()).map(|(a, b)| (a - b).powi(2)).sum();
    Ok(sum.sqrt())
}

/// Модуль rust_bridge - экспортируем функции в Python
#[pymodule]
fn rust_bridge(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(cosine_similarity, m)?)?;
    m.add_function(wrap_pyfunction!(euclidean_distance, m)?)?;
    Ok(())
}