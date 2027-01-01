//! Mesh loops of the exporters (ritmo/io/alembic_write.py).
use numpy::{PyArray2, PyReadonlyArray1, PyReadonlyArray2, PyReadonlyArray3, PyReadwriteArray2};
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

fn rows3<'py, T: numpy::Element>(py: Python<'py>, v: Vec<T>) -> PyResult<Bound<'py, PyArray2<T>>> {
    let n = v.len() / 3;
    let a = numpy::ndarray::Array2::from_shape_vec((n, 3), v).map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(PyArray2::from_owned_array(py, a))
}

/// Points of deformed curves (ritmo/core/gather.py): row i is the sum of vals[k] * G[cols[k]..cols[k] + 3] for k in
/// ptr[i]..ptr[i + 1].
#[pyfunction]
pub fn sample_rows<'py>(
    py: Python<'py>,
    g: PyReadonlyArray1<'py, f64>,
    ptr: PyReadonlyArray1<'py, i64>,
    cols: PyReadonlyArray1<'py, i64>,
    vals: PyReadonlyArray1<'py, f64>,
) -> PyResult<Bound<'py, PyArray2<f64>>> {
    let (g, ptr, cols, vals) = (g.as_slice()?, ptr.as_slice()?, cols.as_slice()?, vals.as_slice()?);
    let bad = || PyValueError::new_err("curve table out of range");
    let mut out = Vec::with_capacity(ptr.len().saturating_sub(1) * 3);
    for w in ptr.windows(2) {
        let r = usize::try_from(w[0]).map_err(|_| bad())?..usize::try_from(w[1]).map_err(|_| bad())?;
        let (c, v) = (cols.get(r.clone()).ok_or_else(bad)?, vals.get(r).ok_or_else(bad)?);
        let mut p = [0.0f64; 3];
        for (&c, &v) in c.iter().zip(v) {
            let c = usize::try_from(c).map_err(|_| bad())?;
            let q = g.get(c..c.saturating_add(3)).ok_or_else(bad)?;
            p[0] += v * q[0];
            p[1] += v * q[1];
            p[2] += v * q[2];
        }
        out.extend(p);
    }
    rows3(py, out)
}

/// Points (n, 3) times their own matrix mats[which[i]] (4x4, row vectors), as float32.
#[pyfunction]
pub fn transform_rows<'py>(
    py: Python<'py>,
    points: PyReadonlyArray2<'py, f64>,
    mats: PyReadonlyArray3<'py, f64>,
    which: PyReadonlyArray1<'py, i64>,
) -> PyResult<Bound<'py, PyArray2<f32>>> {
    let (ps, ms) = (points.as_array().dim(), mats.as_array().dim());
    if ps.1 != 3 || ms.1 != 4 || ms.2 != 4 || which.len()? != ps.0 {
        return Err(PyValueError::new_err("points (n, 3), mats (m, 4, 4) and which (n) do not match"));
    }
    let (p, m, which) = (points.as_slice()?, mats.as_slice()?, which.as_slice()?);
    let mut out = Vec::with_capacity(p.len());
    for (q, &w) in p.chunks_exact(3).zip(which) {
        let m = usize::try_from(w)
            .ok()
            .filter(|&w| w < ms.0)
            .map(|w| &m[16 * w..16 * w + 16])
            .ok_or_else(|| PyValueError::new_err("matrix index out of range"))?;
        for j in 0..3 {
            out.push((q[0] * m[j] + q[1] * m[4 + j] + q[2] * m[8 + j] + m[12 + j]) as f32);
        }
    }
    rows3(py, out)
}

/// dst[first..first + idx.len(), 0..3] = src[idx]
#[pyfunction]
pub fn copy_rows(
    mut dst: PyReadwriteArray2<'_, f32>,
    first: usize,
    src: PyReadonlyArray2<'_, f32>,
    idx: PyReadonlyArray1<'_, i64>,
) -> PyResult<()> {
    let (rows, width) = dst.as_array().dim();
    let (n, sw) = src.as_array().dim();
    let (src, idx) = (src.as_slice()?, idx.as_slice()?);
    if width < 3 || sw != 3 || first > rows || idx.len() > rows - first {
        return Err(PyValueError::new_err("rows do not fit"));
    }
    if idx.iter().any(|&i| i < 0 || i as usize >= n) {
        return Err(PyValueError::new_err("row index out of range"));
    }
    let dst = &mut dst.as_slice_mut()?[first * width..];
    for (d, &i) in dst.chunks_exact_mut(width).zip(idx) {
        let i = i as usize * 3;
        d[..3].copy_from_slice(&src[i..i + 3]);
    }
    Ok(())
}
