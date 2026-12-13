use egui::{Color32, Pos2, Response, Sense, Shape, Stroke, Ui, Vec2};

#[derive(Clone, Copy)]
pub enum Icon {
    Home,
    Back,
    Forward,
    Reload,
}

/// Navigation uses vector strokes so missing font glyphs cannot hide the controls.
pub fn button(ui: &mut Ui, icon: Icon, enabled: bool, tooltip: &str) -> Response {
    ui.add_enabled_ui(enabled, |ui| {
        let (rect, response) = ui.allocate_exact_size(Vec2::splat(30.0), Sense::click());
        let visuals = ui.style().interact(&response);
        let fill = if response.hovered() {
            visuals.bg_fill
        } else {
            Color32::TRANSPARENT
        };
        ui.painter().rect_filled(rect, 5.0, fill);
        let stroke = Stroke::new(1.7_f32, visuals.text_color());
        let center = rect.center();
        let p = |x: f32, y: f32| Pos2::new(center.x + x, center.y + y);
        match icon {
            Icon::Back | Icon::Forward => {
                let direction = if matches!(icon, Icon::Back) {
                    -1.0
                } else {
                    1.0
                };
                ui.painter()
                    .line_segment([p(-7.0, 0.0), p(7.0, 0.0)], stroke);
                ui.painter().add(Shape::line(
                    vec![
                        p(direction * 1.0, -6.0),
                        p(direction * 7.0, 0.0),
                        p(direction * 1.0, 6.0),
                    ],
                    stroke,
                ));
            }
            Icon::Home => {
                ui.painter().add(Shape::line(
                    vec![p(-8.0, -1.0), p(0.0, -8.0), p(8.0, -1.0)],
                    stroke,
                ));
                ui.painter().add(Shape::line(
                    vec![p(-6.0, -2.0), p(-6.0, 7.0), p(6.0, 7.0), p(6.0, -2.0)],
                    stroke,
                ));
                ui.painter()
                    .line_segment([p(0.0, 7.0), p(0.0, 2.0)], stroke);
            }
            Icon::Reload => {
                let points = (0..=20)
                    .map(|i| {
                        let angle = -0.65 + i as f32 * 5.1 / 20.0;
                        p(angle.cos() * 7.0, angle.sin() * 7.0)
                    })
                    .collect();
                ui.painter().add(Shape::line(points, stroke));
                ui.painter().add(Shape::line(
                    vec![p(2.0, -5.0), p(7.0, -4.0), p(7.0, -9.0)],
                    stroke,
                ));
            }
        }
        response.on_hover_text(tooltip)
    })
    .inner
}
