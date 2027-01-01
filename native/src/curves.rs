//! Animation curves: keys, tangents and evaluation (ritmo/core/animation.py).
use pyo3::exceptions::{PyIndexError, PyTypeError};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyFloat, PyList, PyString};

/// Tangent type. Names toolanim does not know are kept as they came.
enum Tan {
    Auto,
    Spline,
    Clamped,
    Linear,
    Flat,
    Step,
    Fixed,
    Other(Py<PyString>),
}

impl Tan {
    fn parse(o: &Bound<'_, PyAny>) -> PyResult<Tan> {
        let s = o.cast::<PyString>()?;
        Ok(match &*s.to_cow()? {
            "auto" => Tan::Auto,
            "spline" => Tan::Spline,
            "clamped" => Tan::Clamped,
            "linear" => Tan::Linear,
            "flat" => Tan::Flat,
            "step" => Tan::Step,
            "fixed" => Tan::Fixed,
            _ => Tan::Other(s.clone().unbind()),
        })
    }

    fn name(&self, py: Python<'_>) -> Py<PyString> {
        let s = match self {
            Tan::Auto => intern!(py, "auto"),
            Tan::Spline => intern!(py, "spline"),
            Tan::Clamped => intern!(py, "clamped"),
            Tan::Linear => intern!(py, "linear"),
            Tan::Flat => intern!(py, "flat"),
            Tan::Step => intern!(py, "step"),
            Tan::Fixed => intern!(py, "fixed"),
            Tan::Other(s) => return s.clone_ref(py),
        };
        s.clone().unbind()
    }

    fn dup(&self, py: Python<'_>) -> Tan {
        match self {
            Tan::Auto => Tan::Auto,
            Tan::Spline => Tan::Spline,
            Tan::Clamped => Tan::Clamped,
            Tan::Linear => Tan::Linear,
            Tan::Flat => Tan::Flat,
            Tan::Step => Tan::Step,
            Tan::Fixed => Tan::Fixed,
            Tan::Other(s) => Tan::Other(s.clone_ref(py)),
        }
    }
}

/// One key of a curve. Same attributes as the Python class it replaces.
#[pyclass(module = "toolanim_native")]
pub struct Key {
    #[pyo3(get, set)]
    t: f64,
    #[pyo3(get, set)]
    v: f64,
    itype: Tan,
    otype: Tan,
    #[pyo3(get, set)]
    islope: f64,
    #[pyo3(get, set)]
    oslope: f64,
    broken: bool,
    #[pyo3(get, set)]
    iw: Option<f64>,
    #[pyo3(get, set)]
    ow: Option<f64>,
    tick: Option<Py<PyAny>>,
}

impl Key {
    fn dup(&self, py: Python<'_>) -> Key {
        Key {
            t: self.t,
            v: self.v,
            itype: self.itype.dup(py),
            otype: self.otype.dup(py),
            islope: self.islope,
            oslope: self.oslope,
            broken: self.broken,
            iw: self.iw,
            ow: self.ow,
            tick: self.tick.as_ref().map(|t| t.clone_ref(py)),
        }
    }

    fn list<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyList>> {
        if !self.broken && self.iw.is_none() && self.ow.is_none() && self.tick.is_none() {
            let f = |x: f64| PyFloat::new(py, x).into_any().unbind(); // nearly every key
            let (i, o) = (self.itype.name(py).into_any(), self.otype.name(py).into_any());
            return PyList::new(py, [f(self.t), f(self.v), i, o, f(self.islope), f(self.oslope)]);
        }
        let r = PyList::empty(py);
        r.append(self.t)?;
        r.append(self.v)?;
        r.append(self.itype.name(py))?;
        r.append(self.otype.name(py))?;
        r.append(self.islope)?;
        r.append(self.oslope)?;
        let weights = self.iw.is_some() || self.ow.is_some();
        let tick = match &self.tick {
            Some(t) if t.bind(py).is_truthy()? => Some(t),
            _ => None,
        };
        if self.broken || weights || tick.is_some() {
            r.append(self.broken)?;
        }
        if weights || tick.is_some() {
            r.append(self.iw)?;
            r.append(self.ow)?;
        }
        if let Some(t) = tick {
            r.append(t)?;
        }
        Ok(r)
    }
}

#[pymethods]
impl Key {
    #[new]
    #[pyo3(signature = (t, v, itype=None, otype=None, islope=0.0, oslope=0.0, broken=None, iw=None, ow=None, tick=None))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        t: f64,
        v: f64,
        itype: Option<&Bound<'_, PyAny>>,
        otype: Option<&Bound<'_, PyAny>>,
        islope: f64,
        oslope: f64,
        broken: Option<&Bound<'_, PyAny>>,
        iw: Option<f64>,
        ow: Option<f64>,
        tick: Option<Py<PyAny>>,
    ) -> PyResult<Key> {
        Ok(Key {
            t,
            v,
            itype: itype.map_or(Ok(Tan::Auto), Tan::parse)?,
            otype: otype.map_or(Ok(Tan::Auto), Tan::parse)?,
            islope,
            oslope,
            broken: broken.map_or(Ok(false), |b| b.is_truthy())?,
            iw,
            ow,
            tick,
        })
    }

    #[getter]
    fn itype(&self, py: Python<'_>) -> Py<PyString> {
        self.itype.name(py)
    }
    #[setter]
    fn set_itype(&mut self, s: &Bound<'_, PyAny>) -> PyResult<()> {
        self.itype = Tan::parse(s)?;
        Ok(())
    }
    #[getter]
    fn otype(&self, py: Python<'_>) -> Py<PyString> {
        self.otype.name(py)
    }
    #[setter]
    fn set_otype(&mut self, s: &Bound<'_, PyAny>) -> PyResult<()> {
        self.otype = Tan::parse(s)?;
        Ok(())
    }
    #[getter]
    fn broken(&self) -> bool {
        self.broken
    }
    #[setter]
    fn set_broken(&mut self, b: &Bound<'_, PyAny>) -> PyResult<()> {
        self.broken = b.is_truthy()?;
        Ok(())
    }
    #[getter]
    fn tick(&self, py: Python<'_>) -> Option<Py<PyAny>> {
        self.tick.as_ref().map(|t| t.clone_ref(py))
    }
    #[setter]
    fn set_tick(&mut self, t: Option<Py<PyAny>>) {
        self.tick = t;
    }

    fn to_list<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyList>> {
        self.list(py)
    }

    #[staticmethod]
    fn from_list(d: &Bound<'_, PyAny>) -> PyResult<Key> {
        parse_key(d)
    }

    /// copy.copy / copy.deepcopy / pickle.
    fn __reduce__<'py>(slf: &Bound<'py, Self>) -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>)> {
        let py = slf.py();
        let k = slf.borrow();
        let args = (
            k.t,
            k.v,
            k.itype.name(py),
            k.otype.name(py),
            k.islope,
            k.oslope,
            k.broken,
            k.iw,
            k.ow,
            k.tick.as_ref().map(|t| t.clone_ref(py)),
        );
        Ok((slf.get_type().into_any(), args.into_pyobject(py)?.into_any()))
    }

    fn __repr__(&self) -> String {
        format!("Key({}, {})", self.t, self.v)
    }
}

fn parse_key(d: &Bound<'_, PyAny>) -> PyResult<Key> {
    let n = d.len()?;
    if !(2..=10).contains(&n) {
        return Err(PyTypeError::new_err(format!("a key has 2 to 10 values, not {n}")));
    }
    let at = |i: usize| -> PyResult<Option<Bound<'_, PyAny>>> {
        if i < n {
            Ok(Some(d.get_item(i)?))
        } else {
            Ok(None)
        }
    };
    let num = |i: usize| -> PyResult<f64> { at(i)?.map_or(Ok(0.0), |x| x.extract()) };
    let opt = |i: usize| -> PyResult<Option<f64>> { at(i)?.map_or(Ok(None), |x| x.extract()) };
    let tan = |i: usize| -> PyResult<Tan> { at(i)?.map_or(Ok(Tan::Auto), |x| Tan::parse(&x)) };
    Ok(Key {
        t: num(0)?,
        v: num(1)?,
        itype: tan(2)?,
        otype: tan(3)?,
        islope: num(4)?,
        oslope: num(5)?,
        broken: at(6)?.map_or(Ok(false), |x| x.is_truthy())?,
        iw: opt(7)?,
        ow: opt(8)?,
        tick: at(9)?.filter(|x| !x.is_none()).map(|x| x.unbind()),
    })
}

type KeyRef<'py> = PyRef<'py, Key>;

fn key<'py>(ks: &Bound<'py, PyList>, i: usize) -> PyResult<KeyRef<'py>> {
    Ok(ks.get_item(i)?.cast_into::<Key>()?.try_borrow()?)
}

// ------------------------------------------------------------------ whole curves

#[pyfunction]
pub fn copy_keys<'py>(py: Python<'py>, keys: &Bound<'py, PyList>) -> PyResult<Bound<'py, PyList>> {
    let mut out = Vec::with_capacity(keys.len());
    for k in keys.iter() {
        out.push(Py::new(py, k.cast::<Key>()?.try_borrow()?.dup(py))?);
    }
    PyList::new(py, out)
}

/// The keys of a curve packed in one block: what an undo step stores. Thousands of Python objects per step made every
/// edit of a long animation stutter.
#[pyclass(module = "toolanim_native", frozen)]
pub struct KeyBlock(Vec<Key>);

#[pymethods]
impl KeyBlock {
    fn __len__(&self) -> usize {
        self.0.len()
    }
}

#[pyfunction]
pub fn pack_keys(py: Python<'_>, keys: &Bound<'_, PyList>) -> PyResult<KeyBlock> {
    let mut out = Vec::with_capacity(keys.len());
    for k in keys.iter() {
        out.push(k.cast::<Key>()?.try_borrow()?.dup(py));
    }
    Ok(KeyBlock(out))
}

/// New keys from a block (the block stays as it was).
#[pyfunction]
pub fn unpack_keys<'py>(py: Python<'py>, block: &Bound<'py, KeyBlock>) -> PyResult<Bound<'py, PyList>> {
    let mut out = Vec::with_capacity(block.get().0.len());
    for k in &block.get().0 {
        out.push(Py::new(py, k.dup(py))?);
    }
    PyList::new(py, out)
}

#[pyfunction]
pub fn key_times<'py>(py: Python<'py>, keys: &Bound<'py, PyList>) -> PyResult<Bound<'py, PyList>> {
    let mut out = Vec::with_capacity(keys.len());
    for k in keys.iter() {
        out.push(k.cast::<Key>()?.try_borrow()?.t);
    }
    PyList::new(py, out)
}

#[pyfunction]
pub fn keys_from_lists<'py>(py: Python<'py>, lists: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyList>> {
    let mut out = Vec::new();
    for d in lists.try_iter()? {
        out.push(Py::new(py, parse_key(&d?)?)?);
    }
    PyList::new(py, out)
}

#[pyfunction]
pub fn keys_to_lists<'py>(py: Python<'py>, keys: &Bound<'py, PyList>) -> PyResult<Bound<'py, PyList>> {
    let mut out = Vec::with_capacity(keys.len());
    for k in keys.iter() {
        out.push(k.cast::<Key>()?.try_borrow()?.list(py)?);
    }
    PyList::new(py, out)
}

/// Python's max(a, b): b only when it is greater.
fn pymax(a: f64, b: f64) -> f64 {
    if b > a { b } else { a }
}
fn pymin(a: f64, b: f64) -> f64 {
    if b < a { b } else { a }
}

/// Slopes of the keys whose tangents are not fixed (Maya-like).
#[pyfunction]
pub fn recompute_keys(keys: &Bound<'_, PyList>) -> PyResult<()> {
    let ks: Vec<Bound<'_, Key>> = keys.iter().map(|k| k.cast_into::<Key>()).collect::<Result<_, _>>()?;
    let n = ks.len();
    let mut tv = Vec::with_capacity(n);
    for k in &ks {
        let k = k.try_borrow()?;
        tv.push((k.t, k.v));
    }
    for i in 0..n {
        let (t, v) = tv[i];
        let mut k = ks[i].try_borrow_mut()?;
        for incoming in [true, false] {
            let typ = if incoming { &k.itype } else { &k.otype };
            let s = match typ {
                Tan::Fixed => continue,
                Tan::Flat | Tan::Step => 0.0,
                Tan::Linear => {
                    if incoming && i > 0 {
                        (v - tv[i - 1].1) / pymax(t - tv[i - 1].0, 1e-9)
                    } else if !incoming && i + 1 < n {
                        (tv[i + 1].1 - v) / pymax(tv[i + 1].0 - t, 1e-9)
                    } else {
                        0.0
                    }
                }
                _ if i > 0 && i + 1 < n => {
                    let (p, nx) = (tv[i - 1], tv[i + 1]);
                    let s = (nx.1 - p.1) / pymax(nx.0 - p.0, 1e-9);
                    if matches!(typ, Tan::Auto | Tan::Clamped) {
                        // no overshoot: flat on extrema, clamped near the neighbours
                        if (v - p.1) * (nx.1 - v) <= 0.0 {
                            0.0
                        } else {
                            let s1 = 3.0 * (v - p.1) / pymax(t - p.0, 1e-9);
                            let s2 = 3.0 * (nx.1 - v) / pymax(nx.0 - t, 1e-9);
                            let sign = if s > 0.0 { 1.0 } else if s < 0.0 { -1.0 } else { s };
                            sign * pymin(pymin(s.abs(), s1.abs()), s2.abs())
                        }
                    } else {
                        s
                    }
                }
                Tan::Spline if n > 1 => {
                    if i == 0 {
                        (tv[1].1 - v) / pymax(tv[1].0 - t, 1e-9)
                    } else {
                        (v - tv[i - 1].1) / pymax(t - tv[i - 1].0, 1e-9)
                    }
                }
                _ => 0.0,
            };
            if incoming {
                k.islope = s;
            } else {
                k.oslope = s;
            }
        }
    }
    Ok(())
}

// ------------------------------------------------------------------ evaluation

#[derive(Clone, Copy, PartialEq)]
enum Inf {
    Constant,
    Linear,
    Cycle,
    CycleRelative,
    Oscillate,
}

fn infinity(c: &Bound<'_, PyAny>, name: &Bound<'_, PyString>) -> PyResult<Inf> {
    let o = c.getattr(name)?;
    let Ok(s) = o.cast::<PyString>() else { return Ok(Inf::Constant) };
    Ok(match &*s.to_cow()? {
        "linear" => Inf::Linear,
        "cycle" => Inf::Cycle,
        "cycleRelative" => Inf::CycleRelative,
        "oscillate" => Inf::Oscillate,
        _ => Inf::Constant,
    })
}

fn cycles(i: Inf) -> bool {
    matches!(i, Inf::Cycle | Inf::CycleRelative | Inf::Oscillate)
}

fn eval(c: &Bound<'_, PyAny>, ks: &Bound<'_, PyList>, t: f64) -> PyResult<f64> {
    let py = c.py();
    let n = ks.len();
    if n == 0 {
        return Ok(0.0);
    }
    let first = key(ks, 0)?;
    let last = key(ks, n - 1)?;
    if n > 1 && (t < first.t || t > last.t) {
        let mode = infinity(c, if t < first.t { intern!(py, "pre") } else { intern!(py, "post") })?;
        if cycles(mode) {
            let (t0, t1) = (first.t, last.t);
            let span = t1 - t0;
            if span <= 1e-9 {
                return Ok(first.v);
            }
            let turns = ((t - t0) / span).floor();
            let mut u = t - turns * span;
            if mode == Inf::Oscillate && turns.rem_euclid(2.0) != 0.0 {
                u = t1 - (u - t0);
            }
            let mut v = eval_in(c, ks, &first, &last, u)?;
            if mode == Inf::CycleRelative {
                v += turns * (last.v - first.v);
            }
            return Ok(v);
        }
    }
    eval_in(c, ks, &first, &last, t)
}

fn eval_in(c: &Bound<'_, PyAny>, ks: &Bound<'_, PyList>, first: &Key, last: &Key, t: f64) -> PyResult<f64> {
    let py = c.py();
    let n = ks.len();
    if t <= first.t {
        if n > 1 && infinity(c, intern!(py, "pre"))? == Inf::Linear {
            return Ok(first.v + (t - first.t) * first.islope);
        }
        return Ok(first.v);
    }
    if t >= last.t {
        if n > 1 && infinity(c, intern!(py, "post"))? == Inf::Linear {
            return Ok(last.v + (t - last.t) * last.oslope);
        }
        return Ok(last.v);
    }
    // bisect_right over curve._times, the list the editors keep in step with the keys
    let times = c.getattr(intern!(py, "_times"))?.cast_into::<PyList>()?;
    let (mut lo, mut hi) = (0, times.len());
    while lo < hi {
        let mid = (lo + hi) / 2;
        if t < times.get_item(mid)?.extract::<f64>()? {
            hi = mid;
        } else {
            lo = mid + 1;
        }
    }
    let ai = if lo == 0 { n - 1 } else { lo - 1 }; // Python: index -1 is the last key
    if ai >= n || lo >= n {
        return Err(PyIndexError::new_err("list index out of range"));
    }
    let (a, b) = (key(ks, ai)?, key(ks, lo)?);
    if matches!(a.otype, Tan::Step) {
        return Ok(a.v);
    }
    if (a.ow.is_some() || b.iw.is_some()) && c.getattr(intern!(py, "weighted"))?.is_truthy()? {
        return Ok(bezier(&a, &b, t));
    }
    let h = b.t - a.t;
    let s = (t - a.t) / h;
    let s2 = s * s;
    let s3 = s2 * s;
    Ok((2.0 * s3 - 3.0 * s2 + 1.0) * a.v
        + (s3 - 2.0 * s2 + s) * h * a.oslope
        + (-2.0 * s3 + 3.0 * s2) * b.v
        + (s3 - s2) * h * b.islope)
}

fn bezier(a: &Key, b: &Key, t: f64) -> f64 {
    let h = b.t - a.t;
    let wo = pymin(pymax(a.ow.unwrap_or(h / 3.0), 1e-6), h);
    let wi = pymin(pymax(b.iw.unwrap_or(h / 3.0), 1e-6), h);
    let (x0, x1, x2, x3) = (a.t, a.t + wo, b.t - wi, b.t);
    let (y0, y1, y2, y3) = (a.v, a.v + a.oslope * wo, b.v - b.islope * wi, b.v);
    let (mut lo, mut hi) = (0.0, 1.0);
    for _ in 0..40 {
        let u = 0.5 * (lo + hi);
        let m = 1.0 - u;
        let x = m * m * m * x0 + 3.0 * m * m * u * x1 + 3.0 * m * u * u * x2 + u * u * u * x3;
        if x < t {
            lo = u;
        } else {
            hi = u;
        }
    }
    let u = 0.5 * (lo + hi);
    let m = 1.0 - u;
    m * m * m * y0 + 3.0 * m * m * u * y1 + 3.0 * m * u * u * y2 + u * u * u * y3
}

/// Value of one curve at t.
#[pyfunction]
pub fn eval_curve(c: &Bound<'_, PyAny>, t: f64) -> PyResult<f64> {
    let ks = c.getattr(intern!(c.py(), "keys"))?.cast_into::<PyList>()?;
    eval(c, &ks, t)
}

/// {channel: value at t} of the curves with keys. own: {channel: its own time}, for channels with a time warp.
#[pyfunction]
#[pyo3(signature = (curves, t, own=None))]
pub fn eval_curves<'py>(
    py: Python<'py>,
    curves: &Bound<'py, PyDict>,
    t: f64,
    own: Option<&Bound<'py, PyDict>>,
) -> PyResult<Bound<'py, PyDict>> {
    let out = PyDict::new(py);
    let own = own.filter(|o| !o.is_empty());
    for (cid, c) in curves.iter() {
        let ks = c.getattr(intern!(py, "keys"))?.cast_into::<PyList>()?;
        if ks.is_empty() {
            continue;
        }
        let at = match own {
            Some(o) => o.get_item(&cid)?.map_or(Ok(t), |x| x.extract())?,
            None => t,
        };
        out.set_item(cid, eval(&c, &ks, at)?)?;
    }
    Ok(out)
}
