package org.matsim.core.mobsim.qsim.qnetsimengine;

import java.util.List;

import org.matsim.core.mobsim.qsim.QSim;

import jakarta.inject.Inject;

/**
 * Network engine of the QSim that moves nodes and links in the calling thread.
 *
 * <p>MATSim's own engine hands both steps to a thread pool in every simulated second, also when
 * {@code qsim.numberOfThreads} is 1. For a 1% sample the hand-over takes far longer than the work.
 * With one thread the order of the work is the same, so the results are the same.
 *
 * <p>It lives in MATSim's package because the base class is package-private.
 */
public final class SequentialQNetsimEngine extends AbstractQNetsimEngine<SequentialQNetsimEngine.Runner> {

	@Inject
	public SequentialQNetsimEngine(QSim qsim, QNetworkFactory networkFactory) {
		super(qsim, networkFactory);
	}

	@Override
	protected List<Runner> initQSimEngineRunners() {
		return List.of(new Runner());
	}

	@Override
	protected void run(double time) {
		for (Runner runner : getQnetsimEngineRunner()) {
			runner.setTime(time);
			runner.moveNodes();
			runner.moveLinks();
		}
	}

	@Override
	protected void initMultiThreading() {
	}

	@Override
	protected void finishMultiThreading() {
	}

	static final class Runner extends AbstractQNetsimEngineRunner {
		@Override
		public void afterSim() {
		}
	}
}
