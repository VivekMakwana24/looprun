Pod::Spec.new do |s|
  s.name             = 'looprun_live_activity'
  s.version          = '0.1.0'
  s.summary          = 'Looprun run on the iPhone lock screen (Live Activity).'
  s.description      = 'Starts, updates and ends the Live Activity of a run that Looprun is recording.'
  s.homepage         = 'https://github.com/VivekMakwana24/looprun'
  s.license          = { :type => 'Proprietary' }
  s.author           = { 'Looprun' => 'looprun' }
  s.source           = { :path => '.' }
  s.source_files     = 'looprun_live_activity/Sources/looprun_live_activity/**/*.swift'
  s.dependency 'Flutter'
  s.platform = :ios, '13.0'
  s.pod_target_xcconfig = { 'DEFINES_MODULE' => 'YES', 'EXCLUDED_ARCHS[sdk=iphonesimulator*]' => 'i386' }
  s.swift_version = '5.0'
end
