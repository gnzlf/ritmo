//! toolanim_native: the loops of toolanim that were slow in Python.
//!
//! Every function here has a Python twin in the module that uses it (ritmo/core/animation.py,
//! ritmo/io/alembic_write.py): toolanim works without this module, only slower. Both must give the same numbers
//! bit for bit (tests/test_native.py), so the order of the operations follows the Python code on purpose.
mod curves;
mod mesh;

use pyo3::prelude::*;

/// Bumped when a function changes its arguments or its meaning: ritmo/native.py ignores a module with another number.
const API: u32 = 1;

#[pymodule]
fn toolanim_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("API", API)?;
    m.add_class::<curves::Key>()?;
    m.add_function(wrap_pyfunction!(curves::eval_curve, m)?)?;
    m.add_function(wrap_pyfunction!(curves::eval_curves, m)?)?;
    m.add_function(wrap_pyfunction!(curves::recompute_keys, m)?)?;
    m.add_function(wrap_pyfunction!(curves::copy_keys, m)?)?;
    m.add_class::<curves::KeyBlock>()?;
    m.add_function(wrap_pyfunction!(curves::pack_keys, m)?)?;
    m.add_function(wrap_pyfunction!(curves::unpack_keys, m)?)?;
    m.add_function(wrap_pyfunction!(curves::key_times, m)?)?;
    m.add_function(wrap_pyfunction!(curves::keys_from_lists, m)?)?;
    m.add_function(wrap_pyfunction!(curves::keys_to_lists, m)?)?;
    m.add_function(wrap_pyfunction!(mesh::smooth_normals, m)?)?;
    m.add_function(wrap_pyfunction!(mesh::sample_rows, m)?)?;
    m.add_function(wrap_pyfunction!(mesh::transform_rows, m)?)?;
    m.add_function(wrap_pyfunction!(mesh::copy_rows, m)?)?;
    Ok(())
}
