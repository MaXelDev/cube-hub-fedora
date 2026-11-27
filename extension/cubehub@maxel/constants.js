// Every tunable value of the widget (port of the widget part of Constants.swift).
// Sizes in logical pixels (macOS points). Keep in step with cubehub/constants.py.

export const Colors = {
    cardBackground: [0, 0, 0],
    cardBorder: [0x3a, 0x3a, 0x3c],
    primaryText: [1 * 255, 255, 255],
    secondaryText: [0x8e, 0x8e, 0x93],
    waiting: [0xe5, 0x67, 0x1a],
    working: [0x6e, 0xb4, 0xf5],
    completed: [0x3f, 0xbf, 0x6e],
    backCardName: [0xdd, 0xdd, 0xdd],
};

export const STATUS_COLOR = {working: Colors.working, waiting: Colors.waiting, done: Colors.completed};
export const LONG_LABEL = {working: 'bosse', waiting: 'attend ta réponse', done: 'terminé'};
export const SHORT_LABEL = {working: 'bosse', waiting: 'attend', done: 'terminé'};

export const FrontCard = {
    width: 360,
    height: 84,
    cornerRadius: 18,
    borderWidth: 1,
    cubeHeight: 64,
    cubeLeadingPadding: 12,
    cubeToTextSpacing: 12,
    trailingPadding: 16,
    lineSpacing: 3,
    projectNameFontSize: 15,
    taskFontSize: 12.5,
    statusFontSize: 11.5,
    collapsedSide: 84,
    collapseAnimationDuration: 0.4,
};

export const BackCard = {
    visibleHeight: 24,
    hiddenHeight: 30,
    maxCount: 2,
    horizontalPadding: 16,
    dotSize: 7,
    dotToNameSpacing: 8,
    fontSize: 11.5,
    swapAnimationDuration: 0.45,
    contentFadeOutDuration: 0.12,
    contentFadeInDuration: 0.2,
    contentFadeInDelay: 0.22,
    jumpDepth: 5,
    jumpDuration: 0.45,
    jumpDotScale: 1.8,
};

export const Halo = {
    fadeDuration: 0.4,
    lapDuration: 2.6,
    trailFraction: 0.25,
    trailPieces: 48,
    workingMaxOpacity: 0.65,
    workingLineWidth: 2,
    workingGlowWidth: 5,
    workingGlowBlur: 5,
    waitingOpacity: 0.45,
    waitingLineWidth: 2,
    waitingGlowWidth: 4,
    waitingGlowBlur: 6,
    completedOpacity: 0.75,
    entranceDuration: 0.45,
    entranceGatherDuration: 0.8,
    entranceInflate: 16,
    entranceMaxOpacity: 0.95,
    entranceLineWidth: 2,
    entranceGlowBlur: 5,
    entranceCubePop: 0.06,
    entranceCubePopDuration: 0.35,
};

export const Cube = {
    workingFrameMs: 90,
    workingLongFramesMs: {1: 1000, 11: 1000, 21: 1000, 4: 500, 14: 500},
    workingBlinkFrames: new Set([7, 8, 9, 10, 17, 18, 19, 20]),
    blinkFrameMs: 60,
    workingExitFrames: new Set([1, 6, 11, 16, 21]),
    fallAsleepFrameMs: 180,
    fallAsleepLongFramesMs: {3: 250, 6: 250, 8: 250, 9: 250, 10: 400},
    breathAmplitude: 0.03,
    breathPeriod: 3.0,
    breathReleaseDuration: 0.3,
    wakeUpSleepFrames: [9, 8, 7, 6, 5, 4, 1],
    wakeUpFrameMs: 100,
    wakeUpBlinkFrames: [7, 9, 7, 1],
    jumpDuration: 0.4,
    jumpHeight: 8,
    smallJumpHeight: 5,
    initialJumpCount: 2,
    reminderJumpInterval: 4.0,
    landingSquash: 0.12,
    colorFadeDuration: 0.3,
    celebrationDuration: 3.0,
    celebrationJumpHeight: 14,
    leftEyeRest: [467, 490],
    rightEyeRest: [801, 489],
    eyeSize: [100, 258],
    eyeMaxOffset: 60,
    eyeFollowDistance: 300,
    eyeFollowSmoothing: 0.08,
    eyeUpdatesPerSecond: 60.0,
    doneEyeFollowDuration: 60.0,
    sourceCrop: [236, 160, 900, 870],
};

export const MenuBar = {
    iconHeight: 18,
    jumpHeight: 2.5,
    framesPerSecond: 20.0,
    sleepFrame: 10,
};

export const Telegram = {
    remoteIconSpacing: 2,
    bellSize: 13,
    bellHitScale: 1.7,
    frontBellTopInset: 6,
    frontBellTrailingInset: 8,
    backBellSize: 10.5,
    backBellToStatusSpacing: 4,
    bellColor: [0x48, 0x48, 0x4c],
    bellHoverColor: [0xe0, 0xe0, 0xe0],
    bellOnColor: [255, 255, 255],
};

export const Window = {
    haloMargin: 20,
    defaultScreenInset: 24,
    dragThreshold: 3,
    doubleClickWindow: 0.25,
    scaleChoices: [1.0, 0.9, 0.8, 0.7, 0.6],
    toggleHotKeyLabel: 'Ctrl+Alt+W',
};

export const Sound = {cueMaxDelay: 3.0};
