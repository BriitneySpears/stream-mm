import SwiftUI
import AVFoundation

@main
struct KinoPlusApp: App {
    @StateObject private var store = KinoStore()

    init() {
        // Configure audio session so playback works even when iPhone silent switch is on
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .moviePlayback, options: [])
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(store)
                .preferredColorScheme(.dark)
                .onAppear {
                    store.start()
                }
        }
    }
}

struct RootView: View {
    @EnvironmentObject private var store: KinoStore
    @Environment(\.scenePhase) private var scenePhase
    @State private var showNewYearConfetti = false
    @State private var confettiBurstId = 0

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()

            switch store.route {
            case .splash:
                SplashView()
                    .transition(.opacity)

            case .profileGate(let allowBack):
                ProfileGateView(allowBack: allowBack)
                    .transition(.opacity)

            case .main:
                MainTabView()
                    .transition(.opacity)
            }

            if showNewYearConfetti {
                NewYear2027ConfettiOverlay(burstId: confettiBurstId)
                    .ignoresSafeArea()
                    .allowsHitTesting(false)
                    .zIndex(999)
                    .transition(.opacity)
            }
        }
        .onChange(of: store.route) { _, _ in
            maybeTriggerHourlyConfetti()
        }
        .onChange(of: scenePhase) { _, _ in
            maybeTriggerHourlyConfetti()
        }
        .sheet(isPresented: $store.showAuthSheet) {
            AuthView()
                .environmentObject(store)
        }
        .sheet(item: $store.selectedDetailsItem) { item in
            DetailsView(initialItem: item)
                .environmentObject(store)
        }
        .fullScreenCover(item: $store.activePlayback) { req in
            PlayerView(request: req)
                .environmentObject(store)
        }
    }

    private func maybeTriggerHourlyConfetti() {
        guard case .main = store.route, scenePhase == .active else { return }
        let now = Date().timeIntervalSince1970
        guard now - store.sessionStore.lastConfettiAt >= 3600 else { return }
        store.sessionStore.lastConfettiAt = now
        confettiBurstId += 1
        let activeBurst = confettiBurstId
        withAnimation(.easeOut(duration: 0.28)) {
            showNewYearConfetti = true
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 4.6) {
            guard confettiBurstId == activeBurst else { return }
            withAnimation(.easeOut(duration: 0.4)) {
                showNewYearConfetti = false
            }
        }
    }
}

private struct NewYearConfettiParticle: Identifiable {
    let id: Int
    let xFrac: CGFloat
    let startY: CGFloat
    let speedY: CGFloat
    let driftAmp: CGFloat
    let driftFreq: CGFloat
    let phase: CGFloat
    let width: CGFloat
    let height: CGFloat
    let spinSpeed: CGFloat
    let color: Color
    let isCircle: Bool
}

private struct NewYear2027ConfettiOverlay: View {
    let burstId: Int
    @State private var startDate = Date()
    private let particles: [NewYearConfettiParticle]

    init(burstId: Int) {
        self.burstId = burstId
        let palette: [Color] = [
            Color(red: 0.96, green: 0.84, blue: 0.43),
            Color(red: 0.93, green: 0.31, blue: 0.53),
            .white,
            Color(red: 0.89, green: 0.06, blue: 0.17),
            Color(red: 0.31, green: 0.89, blue: 0.76),
            Color(red: 1.0, green: 0.62, blue: 0.26)
        ]
        self.particles = (0..<110).map { i in
            NewYearConfettiParticle(
                id: i,
                xFrac: CGFloat.random(in: 0.02...0.98),
                startY: CGFloat.random(in: -360 ... -16),
                speedY: CGFloat.random(in: 170...330),
                driftAmp: CGFloat.random(in: 10...28),
                driftFreq: CGFloat.random(in: 1.8...3.6),
                phase: CGFloat.random(in: 0...(CGFloat.pi * 2)),
                width: CGFloat.random(in: 6...12),
                height: CGFloat.random(in: 4...9),
                spinSpeed: CGFloat.random(in: -5.5...5.5),
                color: palette[i % palette.count],
                isCircle: i % 5 == 0
            )
        }
    }

    var body: some View {
        TimelineView(.animation) { timeline in
            let elapsed = max(0, timeline.date.timeIntervalSince(startDate))
            let fade = elapsed > 3.6 ? max(0, 1 - (elapsed - 3.6) / 1.0) : 1.0

            Canvas { context, size in
                for p in particles {
                    let y = p.startY + CGFloat(elapsed) * p.speedY
                    if y < -30 || y > size.height + 30 { continue }
                    let x = p.xFrac * size.width + sin(CGFloat(elapsed) * p.driftFreq + p.phase) * p.driftAmp
                    let angle = Angle.radians(Double(elapsed) * Double(p.spinSpeed))

                    var particleCtx = context
                    particleCtx.opacity = fade * 0.92
                    particleCtx.translateBy(x: x, y: y)
                    particleCtx.rotate(by: angle)
                    if p.isCircle {
                        let r = CGRect(x: -p.width * 0.4, y: -p.width * 0.4, width: p.width * 0.8, height: p.width * 0.8)
                        particleCtx.fill(Path(ellipseIn: r), with: .color(p.color))
                    } else {
                        let r = CGRect(x: -p.width * 0.5, y: -p.height * 0.5, width: p.width, height: p.height)
                        particleCtx.fill(Path(r), with: .color(p.color))
                    }
                }
            }
        }
        .onAppear {
            startDate = Date()
        }
        .id(burstId)
    }
}

