//! Mesh loops of the exporters (ritmo/io/alembic_write.py).
use numpy::{PyArray2, PyReadonlyArray1, PyReadonlyArray2};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// Smooth vertex normals (area weighted) given per face vertex, in the order of `order`.
/// points (n, 3); counts: vertices of each face; faces: their indices, one face after another.
#[pyfunction]
pub fn smooth_normals<'py>(
    py: Python<'py>,
    points: PyReadonlyArray2<'py, f64>,
    counts: PyReadonlyArray1<'py, i64>,
    faces: PyReadonlyArray1<'py, i64>,
    order: PyReadonlyArray1<'py, i64>,
) -> PyResult<Bound<'py, PyArray2<f32>>> {
    if points.as_array().ncols() != 3 {
        return Err(PyValueError::new_err("points must be (n, 3)"));
    }
    let (p, counts, faces, order) = (points.as_slice()?, counts.as_slice()?, faces.as_slice()?, order.as_slice()?);
    let n = p.len() / 3;
    if faces.iter().any(|&f| f < 0 || f as usize >= n) || order.iter().any(|&o| o < 0 || o as usize >= faces.len()) {
        return Err(PyValueError::new_err("face index out of range"));
    }
    let mut starts = Vec::with_capacity(counts.len());
    let mut at = 0usize;
    for &c in counts {
        if c < 0 {
            return Err(PyValueError::new_err("negative face size"));
        }
        starts.push(at);
        at = at.saturating_add(c as usize);
    }
    if at > faces.len() {
        return Err(PyValueError::new_err("faces is shorter than counts"));
    }
    let out = py.detach(|| {
        let pt = |i: usize| [p[3 * i], p[3 * i + 1], p[3 * i + 2]];
        let mut vn = vec![[0.0f64; 3]; n];
        let biggest = counts.iter().copied().max().unwrap_or(0) as usize;
        let mut fans: Vec<([usize; 3], [f64; 3])> = Vec::with_capacity(counts.len());
        // the sums go in the order numpy does them (k-th triangle of every face; corner a, b, c): same rounding
        for k in 1..biggest.saturating_sub(1) {
            fans.clear();
            for (&s, &c) in starts.iter().zip(counts) {
                if c as usize > k + 1 {
                    let v = [faces[s] as usize, faces[s + k] as usize, faces[s + k + 1] as usize];
                    let (a, b, c) = (pt(v[0]), pt(v[1]), pt(v[2]));
                    let u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
                    let w = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
                    fans.push((
                        v,
                        [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]],
                    ));
                }
            }
            for corner in 0..3 {
                for (v, f) in &fans {
                    let d = &mut vn[v[corner]];
                    d[0] += f[0];
                    d[1] += f[1];
                    d[2] += f[2];
                }
            }
        }
        for d in &mut vn {
            let l = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
            let l = if l < 1e-20 { 1.0 } else { l };
            *d = [d[0] / l, d[1] / l, d[2] / l];
        }
        let mut out = Vec::with_capacity(order.len() * 3);
        for &o in order {
            let d = vn[faces[o as usize] as usize];
            out.extend([d[0] as f32, d[1] as f32, d[2] as f32]);
        }
        out
    });
    let rows = order.len();
    let a = numpy::ndarray::Array2::from_shape_vec((rows, 3), out).map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(PyArray2::from_owned_array(py, a))
}
